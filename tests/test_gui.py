"""Finestra: cartella → lista → ricerca autori (MusicBrainz finto) → correzione → salvataggio."""
import gc
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
tk = pytest.importorskip("tkinter")


_ROOT = None


def _display():
    """C'è uno schermo? La finestra principale creata qui resta, nascosta, per tutti i test."""
    global _ROOT
    for attempt in range(3):
        try:
            _ROOT = tk.Tk()
            _ROOT.withdraw()
            return True
        except tk.TclError:
            time.sleep(1.0)
    return False


pytestmark = pytest.mark.skipif(not _display(), reason="serve uno schermo (xvfb)")


def _tk():
    """Finestra per un test: una finestra figlia di un'unica finestra principale nascosta,
    creata una volta sola. Creare e distruggere più volte la finestra principale nello stesso
    processo fa andare in crash Tk sul Mac (l'app vera ne ha una sola).
    Sui computer Windows di GitHub Tk a volte non riesce a leggere i suoi file di sistema
    (accesso momentaneamente bloccato): si riprova.
    Prima si libera la memoria del test precedente qui, nel thread principale: se lo fa il
    thread della ricerca, Tk sul Mac si blocca («main thread is not in main loop»)."""
    global _ROOT
    gc.collect()
    if _ROOT is None:
        for attempt in range(5):
            try:
                _ROOT = tk.Tk()
                break
            except tk.TclError:
                if attempt == 4:
                    raise
                time.sleep(1.0 + attempt)
        _ROOT.withdraw()
    return tk.Toplevel(_ROOT)


def _pump(root, cond, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        root.update()
        if cond():
            return
        time.sleep(0.02)
    raise TimeoutError("condizione non raggiunta")


def _shot(root, name):
    d = os.environ.get("BORDERO_SHOTS")
    if not d:
        return
    try:
        from PIL import ImageGrab
    except ImportError:
        return
    os.makedirs(d, exist_ok=True)
    root.update()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(d, name))


def test_window_flow(tmp_path, monkeypatch):
    import test_tags  # noqa: F401  (crea WAV)
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    mutagen = pytest.importorskip("mutagen")
    from mutagen.id3 import TCOM, TIT2, TPE1
    from mutagen.wave import WAVE

    music = tmp_path / "musica"
    music.mkdir()
    _wav(music / "01 - Daft Punk - Get Lucky (Radio Edit).wav")
    _wav(music / "02 - Unknown Artist - Untitled.wav")
    p = _wav(music / "03 con tag.wav")
    f = WAVE(str(p))
    f.add_tags()
    f.tags.add(TIT2(encoding=3, text="Nel blu, dipinto di blu"))
    f.tags.add(TPE1(encoding=3, text="Domenico Modugno"))
    f.tags.add(TCOM(encoding=3, text="Domenico Modugno"))
    f.save()
    for name in ("showinfo", "showerror"):
        monkeypatch.setattr(gui.messagebox, name, lambda *a, **k: None)
    opened = []
    monkeypatch.setattr(gui.webbrowser, "open", lambda u: opened.append(u))

    root = _tk()
    fetch = FakeFetch()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=fetch, interval=0))
    try:
        root.geometry("1000x640")
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        assert [r.title for r in app.rows] == ["Get Lucky (Radio Edit)", "Untitled",
                                               "Nel blu, dipinto di blu"]
        assert app.rows[2].source == "tag" and app.rows[0].level == "rosso"
        app.search()
        _pump(root, lambda: not app.busy)
        lucky = app.rows[0]
        assert lucky.source == "MusicBrainz" and "Nile Rodgers" in lucky.composers
        assert app.rows[1].level == "rosso" and "senza autori" in app.rows[1].note
        assert not any("03" in u for u in fetch.urls)          # il brano con tag non si cerca
        assert app.tree.item(str(id(lucky)), "values")[2].startswith("Thomas Bangalter")
        _shot(root, "finestra_lista.png")
        # correzione a mano del brano senza autori
        app.tree.selection_set(str(id(app.rows[1])))
        root.update()
        app.v_title.set("Senza titolo")
        app.v_comp.set("Mario Rossi, Luigi Bianchi")
        app.apply_edit()
        assert app.rows[1].composers == ["Mario Rossi", "Luigi Bianchi"]
        assert app.rows[1].source == "a mano" and app.rows[1].level == "verde"
        app.check_siae()
        assert root.clipboard_get() == "Senza titolo" and opened[-1] == gui.SIAE_URL
        assert "archivioOpere" in gui.SIAE_URL
        app.tree.selection_set(str(id(app.rows[0])))       # Get Lucky (Radio Edit)
        root.update()
        app.check_siae()
        assert root.clipboard_get() == "Get Lucky"           # titolo pulito per la ricerca
        app.tree.selection_set(str(id(app.rows[1])))
        root.update()
        _shot(root, "finestra_correzione.png")
        for ext in (".xlsx", ".csv", ".pdf", ".txt"):
            out = str(tmp_path / ("lista" + ext))
            monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda o=out, **k: o)
            app.save_list()
            assert os.path.getsize(out) > 0, ext
        # togliere dalla lista non cancella i file
        app.tree.selection_set(str(id(app.rows[0])))
        app.remove_selected()
        assert len(app.rows) == 2 and len(os.listdir(music)) == 3
    finally:
        app.quit()
    # al riavvio la lista è vuota; riaprendo la cartella ricerche e correzioni sono
    # ricordate, nessuna nuova richiesta
    n = len(fetch.urls)
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=fetch, interval=0))
    try:
        root.update()
        assert app.rows == []
        app.open_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        man = [r for r in app.rows if r.source == "a mano"]
        assert man and man[0].composers == ["Mario Rossi", "Luigi Bianchi"]
        app.search()
        _pump(root, lambda: not app.busy)
        assert len(fetch.urls) == n
    finally:
        app.quit()


def test_discogs_fallback_and_settings(tmp_path, monkeypatch):
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_dg import FakeFetch as DgFetch
    from fake_mb import FakeFetch
    from test_tags import _wav
    pytest.importorskip("mutagen")
    music = tmp_path / "musica"
    music.mkdir()
    _wav(music / "01 - DJ Uno - Notte Bianca (Club Mix).wav")
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
    monkeypatch.setattr(gui, "data_dir", lambda: str(tmp_path / "dati"))
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        assert app.dg is None
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        app.search()                                   # solo MusicBrainz: non trovato
        _pump(root, lambda: not app.busy)
        row = app.rows[0]
        assert row.searched and not row.composers and row.level == "rosso"
        assert "token" in app.v_dg.get() and "Discogs" in app.v_status.get()
        # token nelle impostazioni → Discogs per i brani ancora senza autori
        app.dg_fetch = dg = DgFetch()
        w = app.show_settings()
        app._settings_token.set("  token-di-prova ")
        app._settings_save()
        assert app.memory.settings["discogs_token"] == "token-di-prova" and app.dg is not None
        assert not w.winfo_exists()
        app.search()
        _pump(root, lambda: not app.busy)
        assert row.source == "Discogs" and row.composers == ["Luca Verdi", "Anna Bianchi"]
        assert row.lyricists == ["Sara Neri"] and row.searched_dg and dg.urls
        assert app.tree.item(str(id(row)), "values")[5].startswith("Discogs")
        assert app.v_dg.get() == "Discogs attivo"
        opened = []
        monkeypatch.setattr(gui.webbrowser, "open", lambda u: opened.append(u))
        app.tree.selection_set(str(id(row)))
        root.update()
        app.open_discogs()
        assert opened[-1] == "https://www.discogs.com/release/101"
        _shot(root, "finestra_discogs.png")
    finally:
        app.quit()


def test_covers_button(tmp_path, monkeypatch):
    from bordero import covers, gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_covers import JPEG
    from test_tags import _wav
    pytest.importorskip("mutagen")
    music = tmp_path / "musica"
    music.mkdir()
    a = _wav(music / "01 - Daft Punk - Get Lucky.wav")
    b = _wav(music / "02 - Nessuno - Brano ignoto.wav")
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(gui, "data_dir", lambda: str(tmp_path / "dati"))
    monkeypatch.setattr(covers, "fetch_image", lambda url, headers=None: JPEG if "rel-ram" in url else None)
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        b_before = open(b, "rb").read()
        app.add_covers()
        _pump(root, lambda: not app.busy)
        lucky, ignoto = app.rows
        assert lucky.has_cover and covers.has_cover(str(a))
        assert app.tree.item(str(id(lucky)), "values")[6] == "✓"
        assert not ignoto.has_cover and open(b, "rb").read() == b_before   # non trovata: intatto
        assert "Copertine aggiunte: 1 su 2" in app.v_status.get()
        # il file è cambiato (solo i tag): la memoria lo ritrova lo stesso
        assert app.memory.get(str(a)).has_cover
        app.add_covers()                      # niente da rifare per il brano che ce l'ha
        _pump(root, lambda: not app.busy)
        assert open(a, "rb").read().count(JPEG) == 1
    finally:
        app.quit()


def test_open_folder_and_start_empty(tmp_path, monkeypatch):
    """«Apri cartella» sostituisce la lista; alla riapertura la lista è vuota ma la
    finestra di scelta parte dall'ultima cartella usata."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    pytest.importorskip("mutagen")
    a, b = tmp_path / "serata1", tmp_path / "serata2"
    a.mkdir()
    b.mkdir()
    _wav(a / "01 - Daft Punk - Get Lucky.wav")
    _wav(a / "02 - Nessuno - Brano ignoto.wav")
    _wav(b / "01 - Wax - Ball and Chain.wav")
    mem = str(tmp_path / "mem.json")
    asked = []

    def pick(folder):
        def ask(**k):
            asked.append(k.get("initialdir"))
            return str(folder)
        return ask

    root = _tk()
    app = gui.App(root, memory=Memory(mem), client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", pick(a))
        app.open_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        # i link ai siti compaiono solo con un brano selezionato
        assert not app.links.grid_info()
        app.tree.selection_set(str(id(app.rows[0])))
        _pump(root, lambda: bool(app.links.grid_info()), timeout=5)
        # durata, fonte e copertina: non nella lista ma nei dettagli del brano
        assert tuple(app.tree["displaycolumns"]) == ("chk", "n", "title", "authors", "artist")
        assert "copertina" in app.v_detail.get() and "0:02" in app.v_detail.get()
        app.tree.selection_set([str(id(r)) for r in app.rows])
        _pump(root, lambda: not app.links.grid_info(), timeout=5)
        monkeypatch.setattr(gui.filedialog, "askdirectory", pick(b))
        app.open_folder()                                   # sostituisce, non aggiunge
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        assert app.folders == [str(b)] and app.rows[0].title == "Ball and Chain"
        monkeypatch.setattr(gui.filedialog, "askdirectory", pick(a))
        app.add_folder()                                    # dal menu «Altro»: aggiunge
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        assert app.btn_search.cget("text") == gui.App.SEARCH_TEXT
        # spunte: tutte di default; la lista salvata contiene solo gli spuntati
        assert len(app.checked_rows()) == 3
        assert app.tree.set(str(id(app.rows[0])), "chk") == "☑"
        app.tree.selection_set(str(id(app.rows[0])))
        app.toggle_selected()                               # come il tasto Spazio
        assert app.tree.set(str(id(app.rows[0])), "chk") == "☐"
        out = str(tmp_path / "lista.csv")
        monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: out)
        app.save_list()
        saved = open(out, encoding="utf-8-sig").read()
        assert "Ball and Chain" not in saved and "Get Lucky" in saved
        assert "2 brani su 3 (1 esclusi)" in app.v_status.get()
        # «Cerca autori» salta i non spuntati, a meno di «anche i non spuntati»
        app.toggle_all()                                    # erano 2 su 3: li spunta tutti
        assert len(app.checked_rows()) == 3
        app.toggle_all()                                    # tutti spuntati: li toglie tutti
        assert app.checked_rows() == []
        app.search()
        assert not app.busy and "Niente da cercare" in app.v_status.get()
        app.v_unchk.set(True)
        seen = []
        orig = app._show_current
        monkeypatch.setattr(app, "_show_current", lambda r: (seen.append(r), orig(r)))
        app.search()
        assert app.busy
        _pump(root, lambda: not app.busy)
        # durante la ricerca ogni brano viene evidenziato a turno, alla fine nessuno
        assert [r for r in seen if r is not None] and seen[-1] is None
        assert not any("corrente" in app.tree.item(str(id(r)), "tags") for r in app.rows)
        app.open_folder()                                   # riaprendo, tutti spuntati di nuovo
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        assert len(app.checked_rows()) == 2
    finally:
        app.quit()
    root = _tk()
    app = gui.App(root, memory=Memory(mem), client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        root.update()
        assert app.rows == [] and app.folders == []
        monkeypatch.setattr(gui.filedialog, "askdirectory", pick(b))
        app.open_folder()
        assert asked[-1] == str(a)                          # parte dall'ultima cartella usata
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
    finally:
        app.quit()


def test_open_csv(tmp_path, monkeypatch):
    """«o CSV»: la lista viene dal file CSV, si cerca e si salva come con le cartelle."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky ;Daft Punk\n2;Brano ignoto;Nessuno\n", encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        assert app.rows[0].title == "Get Lucky" and "serata.csv" in app.v_folders.get()
        app.tree.selection_set(str(id(app.rows[0])))
        _pump(root, lambda: "dal CSV" in app.v_detail.get(), timeout=5)
        app.search()
        _pump(root, lambda: not app.busy)
        assert all(r.searched for r in app.rows)
        out = str(tmp_path / "lista.csv")
        monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: out)
        app.save_list()
        assert "Get Lucky" in open(out, encoding="utf-8-sig").read()
        # un CSV senza colonna del titolo: messaggio, la lista resta com'era
        bad = tmp_path / "altro.csv"
        bad.write_text("File;Durata\nx.mp3;1\n", encoding="utf-8")
        errors = []
        monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: errors.append(a))
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(bad),))
        app.open_csv()
        assert errors and len(app.rows) == 2
    finally:
        app.quit()


def test_chiedi_a_gemini(tmp_path, monkeypatch):
    """«Chiedi a Gemini»: propone i nomi corretti, li applichi e la ricerca li usa."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_gemini import Fake
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky grid&edit;Daft Pank\n", encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        row = app.rows[0]
        app.tree.selection_set(str(id(row)))
        _pump(root, lambda: bool(app.links.grid_info()), timeout=5)
        # senza chiave: propone di aprire le impostazioni
        asked = []
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: asked.append(a) or False)
        app.ask_gemini()
        assert asked and not app.busy
        # con la chiave
        w = app.show_settings()
        app._settings_gemini.set(" chiave-di-prova ")
        app._settings_save()
        assert app.memory.settings["gemini_key"] == "chiave-di-prova"
        app.gemini_fetch = Fake(answer={"title": "Get Lucky", "artist": "Daft Punk",
                                        "original_title": "", "original_artist": "",
                                        "note": "Corretto l'artista."})
        app.ask_gemini()
        _pump(root, lambda: getattr(app, "_gemini_win", None) is not None and not app.busy)
        assert app._gemini_vars["artist"].get() == "Daft Punk"
        app._gemini_apply()
        _pump(root, lambda: not app.busy and row.searched)
        assert (row.title, row.artist) == ("Get Lucky", "Daft Punk")
        assert row.composers and row.source == "MusicBrainz"
    finally:
        app.quit()


def test_discogs_errore_non_blocca(tmp_path, monkeypatch):
    """Discogs rifiuta il token: un avviso, la ricerca continua su MusicBrainz per tutti i
    brani, la riga di stato finale lo dice; «Prova Discogs» mostra l'errore o il nome utente."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_dg import FakeFetch as DgFetch, RejectFetch
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Brano ignoto;Nessuno\n2;Altro ignoto;Qualcuno\n"
                 "3;Get Lucky;Daft Punk\n", encoding="utf-8")
    root = _tk()
    mem = Memory(str(tmp_path / "mem.json"))
    mem.settings["discogs_token"] = "sbagliato"
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        app.dg_fetch = RejectFetch()
        app._make_discogs()
        assert app.dg is not None
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        warns = []
        monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a, **k: warns.append(a))
        app.search()
        _pump(root, lambda: not app.busy and warns)
        assert len(warns) == 1 and "token" in warns[0][1]
        assert all(r.searched for r in app.rows)                       # nessun brano saltato
        assert app.rows[2].composers                                   # MusicBrainz ha lavorato
        assert "Discogs non ha funzionato" in app.v_status.get()
        # «Prova Discogs»: errore con il token sbagliato, nome utente con quello giusto
        w = app.show_settings()
        test_dg, dres, test_gem, gres = app._settings_test
        test_dg()
        _pump(root, lambda: dres.cget("text").startswith("✗"), timeout=5)
        assert "token" in dres.cget("text")
        app.dg_fetch = DgFetch()
        test_dg()
        _pump(root, lambda: "paolo_dj" in dres.cget("text"), timeout=5)
        w.destroy()
    finally:
        app.quit()


def test_menu_tasto_destro(tmp_path, monkeypatch):
    """Tasto destro sul brano: «Ripeti scansione» rifà la ricerca anche se era già cercato."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Brano ignoto;Nessuno\n", encoding="utf-8")
    fetch = FakeFetch()
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=fetch, interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        app.search()
        _pump(root, lambda: not app.busy)
        assert "Ripeti scansione" in app.row_menu.entrycget(0, "label")
        row = app.rows[1]
        row.note = "vecchia nota"
        app.tree.selection_set(str(id(row)))
        root.update()
        app.row_menu.invoke(0)                       # come scegliere la voce dal menu
        assert app.busy
        _pump(root, lambda: not app.busy)
        assert row.note != "vecchia nota"            # cercato di nuovo
        app.row_menu.invoke(4)                       # spunta / togli la spunta
        assert not app.is_checked(row)
        # «Rendi attendibile»: il brano con autori diventa verde, quello senza resta com'è
        lucky = app.rows[0]
        infos = []
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: infos.append(a))
        app.tree.selection_set([str(id(r)) for r in app.rows])
        root.update()
        app.row_menu.invoke(2)
        assert lucky.level == "verde" and lucky.source == "a mano"
        assert "confermato a mano" in lucky.note and row.level == "rosso" and not infos
        assert "1 brani resi attendibili" in app.v_status.get()
        app.tree.selection_set(str(id(row)))
        root.update()
        app.row_menu.invoke(2)                       # solo un brano senza autori: spiega
        assert infos and row.level == "rosso"
    finally:
        app.quit()


def test_gemini_automatico(tmp_path, monkeypatch):
    """«Cerca autori»: Discogs → MusicBrainz → Gemini. Con i nomi corretti da Gemini gli autori
    arrivano da MusicBrainz, ma il brano resta giallo (da controllare). Il titolo nella lista
    non cambia. Con l'opzione spenta Gemini non viene chiamato."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_gemini import Fake
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky grid&edit;Daft Pank\n2;Get Lucky;Daft Punk\n",
                 encoding="utf-8")
    root = _tk()
    mem = Memory(str(tmp_path / "mem.json"))
    mem.settings["gemini_key"] = "chiave"
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        fake = Fake(answer={"title": "Get Lucky", "artist": "Daft Punk", "original_title": "",
                            "original_artist": "", "note": "Corretto l'artista."})
        app.gemini_fetch = fake
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        app.v_ai.set(False)
        app.search()
        _pump(root, lambda: not app.busy)
        typo, ok = app.rows
        assert not typo.composers and not fake.reqs                  # spento: niente Gemini
        assert ok.composers                                          # trovato senza Gemini
        app.v_ai.set(True)
        app.search()                                                 # solo il brano mancante
        _pump(root, lambda: not app.busy)
        assert typo.composers and typo.source == "MusicBrainz" and typo.searched_ai
        assert typo.level == "giallo" and "nomi da Gemini" in typo.note
        assert (typo.title, typo.artist) == ("Get Lucky grid&edit", "Daft Pank")
        asked = [json.loads(r.data) for r in fake.reqs if r.data]
        assert len(asked) == 1 and "Daft Pank" in asked[0]["contents"][0]["parts"][0]["text"]
    finally:
        app.quit()


def test_aggiornamenti(tmp_path, monkeypatch):
    """«Controlla aggiornamenti»: avviso con le novità; «Salta questa versione» la nasconde
    al controllo automatico ma non a quello dal menu."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_updater import fetch_of, release
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0), auto_update=False)
    try:
        infos = []
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: infos.append(a))
        app.update_fetch = fetch_of(release(f"v{gui.__version__}"))
        app.check_updates(manual=True)
        _pump(root, lambda: infos, timeout=5)
        assert "ultima versione" in infos[-1][1]
        app.update_fetch = fetch_of(release("v99.0"))
        app.check_updates(manual=True)
        _pump(root, lambda: getattr(app, "_update_win", None) is not None, timeout=5)
        w = app._update_win
        skip = next(b for b in w.winfo_children()[0].winfo_children()[-1].winfo_children()
                    if b.cget("text") == "Salta questa versione")
        skip.invoke()
        assert app.memory.settings["salta_versione"] == "99.0" and not w.winfo_exists()
        app._update_win = None
        app.check_updates(manual=False)                 # automatico: saltata, niente avviso
        t = time.time()
        while time.time() - t < 1.5:
            root.update()
            time.sleep(0.02)
        assert app._update_win is None
    finally:
        app.quit()


def test_impostazioni_token_stato(tmp_path):
    """Menu «Altro»: «Impostazioni Token» con lo stato di Discogs e Gemini (✓ aggiunto, ✗ no)."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        label = lambda: app.menu.entrycget(app._dg_item, "label")  # noqa: E731
        assert "Impostazioni Token" in label() and "Discogs ✗" in label() and "Gemini ✗" in label()
        w = app.show_settings()
        assert w.title() == "Impostazioni Token"
        app._settings_token.set("token")
        app._settings_gemini.set("chiave")
        app._settings_save()
        assert "Discogs ✓" in label() and "Gemini ✓" in label()
    finally:
        app.quit()


def test_genius_dopo_musicbrainz(tmp_path, monkeypatch):
    """Genius dopo Discogs e MusicBrainz: autori trovati, brano giallo, link alla pagina."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_genius import FakeFetch as GnFetch
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Two heads are bitter than one;Cube\n", encoding="utf-8")
    root = _tk()
    mem = Memory(str(tmp_path / "mem.json"))
    mem.settings["genius_token"] = "tok"
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        app.genius_fetch = GnFetch()
        app._make_discogs()
        assert "Genius ✓" in app.menu.entrycget(app._dg_item, "label")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        app.search()
        _pump(root, lambda: not app.busy)
        row = app.rows[0]
        assert row.source == "Genius" and row.composers == ["Ginko", "Naxos"]
        assert row.level == "giallo" and row.searched and row.searched_genius
        opened = []
        monkeypatch.setattr(gui.webbrowser, "open", lambda u: opened.append(u))
        app.tree.selection_set(str(id(row)))
        root.update()
        app.open_genius()
        assert opened == ["https://genius.com/Cube-two-heads"]
        w = app.show_settings()
        gntok, test_gn, gnres = app._settings_genius
        test_gn()
        _pump(root, lambda: gnres.cget("text").startswith("✓"), timeout=5)
        w.destroy()
    finally:
        app.quit()


def test_filtro_file_lista(tmp_path, monkeypatch):
    """«Filtro file lista»: i titoli salvati sono puliti, quelli nella lista no; si può
    spegnere e cambiare l'elenco delle parole."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Living on my own grid&edit;Freddie Mercury\n"
                 "2;Feeling Good (Extended Mix) beatgrid;Fahlberg\n3;Body Talk;Imagination\n",
                 encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        out = str(tmp_path / "lista.csv")
        monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: out)
        app.save_list()
        saved = open(out, encoding="utf-8-sig").read()
        assert ";Living on my own;" in saved and ";Feeling Good;" in saved and "grid" not in saved
        assert "2 titoli puliti dal filtro" in app.v_status.get()
        assert app.rows[0].title == "Living on my own grid&edit"      # nella lista com'era
        # finestra: solo le parole, senza togliere le versioni
        w = app.show_filter()
        v_on, v_ver, txt, v_try, res, save = app._filter_ui
        v_ver.set(False)
        txt.delete("1.0", "end")
        txt.insert("1.0", "beatgrid\n")
        v_try.set("Feeling Good (Extended Mix) beatgrid")
        root.update()
        assert res.cget("text") == "→ Feeling Good (Extended Mix)"
        save()
        assert not w.winfo_exists() and app.memory.settings["filtro_parole"] == ["beatgrid"]
        app.save_list()
        saved = open(out, encoding="utf-8-sig").read()
        assert ";Feeling Good (Extended Mix);" in saved and ";Living on my own grid&edit;" in saved
        app.memory.settings["filtro_attivo"] = False                  # spento: titoli com'erano
        app.save_list()
        assert "beatgrid" in open(out, encoding="utf-8-sig").read()
    finally:
        app.quit()


def test_archivio_brani_sicuri(tmp_path, monkeypatch):
    """Un brano confermato a mano entra nell'archivio; in un'altra lista (titolo con note da DJ)
    è subito verde e la ricerca lo salta. «Rendi attendibile» lo mette nell'archivio."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    a = tmp_path / "serata1.csv"
    a.write_text("#;Title;Artist\n1;Living On My Own;Freddie Mercury\n2;Get Lucky;Daft Punk\n",
                 encoding="utf-8")
    b = tmp_path / "serata2.csv"
    b.write_text("#;Title;Artist\n1;Living on my own grid&edit;Freddie Mercury\n", encoding="utf-8")
    fetch = FakeFetch()
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=fetch, interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(a),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        row = app.rows[0]
        app.tree.selection_set(str(id(row)))
        _pump(root, lambda: app.v_title.get() == "Living On My Own", timeout=5)
        app.v_comp.set("Freddie Mercury")
        app.apply_edit()
        assert row.source == "a mano" and len(app.archive) == 1
        app.search()                                       # Get Lucky da MusicBrainz
        _pump(root, lambda: not app.busy)
        lucky = app.rows[1]
        app.tree.selection_set(str(id(lucky)))
        root.update()
        app.mark_trusted()
        assert len(app.archive) == 2
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(b),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        again = app.rows[0]
        assert again.source == "archivio" and again.composers == ["Freddie Mercury"]
        assert again.level == "verde"
        n = len(fetch.urls)
        app.search()
        _pump(root, lambda: not app.busy)
        assert len(fetch.urls) == n                        # niente richieste: era già pronto
    finally:
        app.quit()


def test_contatore_tempo_ricerca(tmp_path, monkeypatch):
    """Durante la ricerca c'è il contatore; alla fine il tempo totale e quello per brano."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    assert gui.fmt_elapsed(65) == "1:05" and gui.fmt_elapsed(3725) == "1:02:05"
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Brano ignoto;Nessuno\n", encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        assert app.v_timer.get() == ""                     # leggere la lista non conta
        app.search()
        assert app.v_timer.get().startswith("⏱")
        _pump(root, lambda: not app.busy)
        assert "a brano" in app.v_timer.get() and " in 0:0" in app.v_status.get()
    finally:
        app.quit()


def test_finestra_archivio(tmp_path, monkeypatch):
    """Finestra dell'archivio: cerca, togli, esporta e importa."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory, Row
    from fake_mb import FakeFetch
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        app.archive.put(Row(path="a", title="Sola", artist="Nessuno", composers=["Mario Rossi"],
                            source="a mano"), extra=[("Sola grid&edit", "Nessuno")])
        app.archive.put(Row(path="b", title="Volare", artist="Modugno", composers=["D. Modugno"],
                            source="a mano"))
        w = app.show_archive()
        w, v_q, tv, v_n, remove, do_export, do_import = app._archive_ui
        assert len(tv.get_children()) == 2 and v_n.get() == "2 brani"   # alias: una riga sola
        # i pulsanti in fondo devono stare interi dentro la finestra
        root.update()
        close = next(b for b in w.winfo_children()[0].winfo_children()[0].winfo_children()
                     if b.cget("text") == "Chiudi")
        assert close.winfo_rooty() + close.winfo_height() <= w.winfo_rooty() + w.winfo_height()
        _shot(w, "finestra_archivio.png")
        v_q.set("modugno")
        root.update()
        assert len(tv.get_children()) == 1
        out = str(tmp_path / "copia.json")
        monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: out)
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: None)
        do_export()
        tv.selection_set(tv.get_children()[0])
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
        remove()
        assert app.archive.get("Volare", "Modugno") is None and len(tv.get_children()) == 0
        monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **k: out)
        do_import()
        assert app.archive.get("Volare", "Modugno") is not None
        w.destroy()
    finally:
        app.quit()


def test_archivio_da_memoria_e_aggiungi_verdi(tmp_path, monkeypatch):
    """All'avvio le conferme già in memoria entrano nell'archivio; «Aggiungi i verdi della
    lista» aggiunge i verdi dopo una conferma."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory, Row
    from fake_mb import FakeFetch
    mem = Memory(str(tmp_path / "mem.json"))
    mem.put(Row(path="csv:sola|nessuno", title="Sola", artist="Nessuno", composers=["A"],
                source="a mano", confidence=1.0))
    mem.save()
    p = tmp_path / "serata.csv"
    p.write_text("Titolo;Artista;Compositori\nVolare;Modugno;Domenico Modugno\nBrano;Qualcuno;\n",
                 encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        assert app.archive.get("Sola", "Nessuno") is not None           # dalla memoria
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        w = app.show_archive()
        answers = []
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: answers.append(a) or True)
        app._archive_add()
        assert answers and "1 brani verdi" in answers[0][1]
        assert app.archive.get("Volare", "Modugno")["composers"] == ["Domenico Modugno"]
        assert app.archive.get("Brano", "Qualcuno") is None             # non verde: fuori
        w.destroy()
        infos = []
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: infos.append(a))
        app.clear()
        assert app.add_greens_to_archive() == 0 and infos               # lista vuota: spiega
    finally:
        app.quit()


def test_musicbrainz_occupato_si_spegne(tmp_path, monkeypatch):
    """MusicBrainz occupato: si spegne da solo con il motivo, la ricerca non si ferma, i brani
    restano da cercare lì; riacceso, la ricerca successiva li riprende."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import BusyFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Brano ignoto;Nessuno\n", encoding="utf-8")
    fetch = BusyFetch(words=["get lucky"])
    client = musicbrainz.Client(None, fetch=fetch, interval=0)
    client.sleep = lambda s: None
    root = _tk()
    mem = Memory(str(tmp_path / "mem.json"))
    app = gui.App(root, memory=mem, client=client)
    try:
        root.geometry("1000x640")
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        warns = []
        monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a, **k: warns.append(a))
        app.search()
        _pump(root, lambda: not app.busy and warns)
        lucky, other = app.rows
        assert len(warns) == 1 and "occupato" in warns[0][1] and "Ho spento MusicBrainz" in warns[0][1]
        assert not app.v_src["mb"].get()
        assert "MusicBrainz spento: occupato" in app.v_src_why.get()
        assert app.btn_src.cget("text") == "⚠ Fonti (1 spenta)"
        assert "spento: occupato" in app.src_menu.entrycget(1, "label")
        assert mem.settings["fonti_spente"] == ["mb"] and "occupato" in mem.settings["fonti_motivo"]["mb"]
        assert not lucky.searched and not other.searched          # da cercare quando si riaccende
        assert "verrà cercato" in lucky.note
        assert "MusicBrainz spento: 2 brani" in app.v_status.get()
        _shot(root, "fonti_spente.png")
        root.update()
        minw = root.minsize()[0]                     # la finestra non si stringe più di così
        assert minw >= app.tb.winfo_reqwidth()
        root.geometry(f"{minw}x640")
        root.update()
        for b in (app.btn_more, app.btn_save, app.btn_src):     # e lì nessuno è schiacciato
            assert b.winfo_width() >= b.winfo_reqwidth(), b.cget("text")
        _shot(root, "barra_minima.png")
        assert client.patience == 4
        app.search()                                              # spento: niente da cercare
        assert not app.busy and "Niente da cercare" in app.v_status.get()
        fetch.words = []                                          # MusicBrainz di nuovo libero
        app.v_src["mb"].set(True)                                 # riacceso a mano
        assert app.v_src_why.get() == "" and mem.settings["fonti_spente"] == []
        assert app.btn_src.cget("text") == "Fonti"
        assert app.src_menu.entrycget(1, "label") == "MusicBrainz"
        app.search()
        _pump(root, lambda: not app.busy)
        assert lucky.searched and lucky.composers and other.searched
    finally:
        app.quit()


def test_fonti_spente_ricordate(tmp_path):
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    mem = Memory(str(tmp_path / "mem.json"))
    mem.settings.update(fonti_spente=["dg", "mb"], fonti_motivo={"mb": "non risponde (23:18)"},
                        gemini_auto=False)
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        assert not app.v_src["mb"].get() and not app.v_src["dg"].get()
        assert app.v_src["gn"].get() and not app.v_src["ai"].get()
        assert app.v_src_why.get() == "MusicBrainz spento: non risponde (23:18)"
        app.v_src["gn"].set(False)
        app.v_src["mb"].set(False)
        app.v_src["dg"].set(False)
        app.search()
        assert "Tutte le fonti sono spente" in app.v_status.get()
    finally:
        app.quit()


def test_inverti_titolo_e_artista(tmp_path, monkeypatch):
    """Tasto destro → «Inverti titolo e artista»: per i file «Titolo - Artista»."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Daft Punk;Get Lucky\n", encoding="utf-8")
    root = _tk()
    mem = Memory(str(tmp_path / "mem.json"))
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        row = app.rows[0]
        assert "Inverti titolo e artista" in app.row_menu.entrycget(7, "label")
        app.tree.selection_set(str(id(row)))
        root.update()
        app.row_menu.invoke(7)
        assert (row.title, row.artist) == ("Get Lucky", "Daft Punk")
        assert app.tree.item(str(id(row)), "values")[1] == "Get Lucky"
        _pump(root, lambda: not app.busy)                     # cercato subito con i nomi giusti
        assert row.composers and row.searched and "Nile Rodgers" in ", ".join(row.composers)
        assert Memory.key(row.path) in mem.rows and mem.rows[Memory.key(row.path)]["title"] == "Get Lucky"
    finally:
        app.quit()


def test_nome_file_titolo_artista(tmp_path, monkeypatch):
    """Altro → «Nome dei file senza tag: Titolo - Artista»: i file senza tag si leggono nel verso
    giusto; i brani con i tag e quelli invertiti a mano non si toccano."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    mutagen = pytest.importorskip("mutagen")
    from mutagen.id3 import TIT2, TPE1
    from mutagen.wave import WAVE
    music = tmp_path / "musica"
    music.mkdir()
    _wav(music / "Get Lucky - Daft Punk.wav")
    _wav(music / "All Right - Silvia Coleman.wav")
    p = _wav(music / "Altro brano - Qualcuno.wav")
    f = WAVE(str(p))
    f.add_tags()
    f.tags.add(TIT2(encoding=3, text="Titolo vero"))
    f.tags.add(TPE1(encoding=3, text="Artista vero"))
    f.save()
    mem = Memory(str(tmp_path / "mem.json"))
    mem.settings["nome_file"] = "ta"
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        by = {r.title: r for r in app.rows}
        assert by["Get Lucky"].artist == "Daft Punk" and by["All Right"].artist == "Silvia Coleman"
        assert by["Titolo vero"].artist == "Artista vero"                  # con i tag: com'è
        app.search()
        _pump(root, lambda: not app.busy)
        assert by["Get Lucky"].composers
        # invertito a mano: poi l'impostazione non lo tocca più
        silvia = by["All Right"]
        app.tree.selection_set(str(id(silvia)))
        root.update()
        app.swap_selected()
        _pump(root, lambda: not app.busy)
        assert (silvia.title, silvia.name_order) == ("Silvia Coleman", "mano")
        app.v_order.set("at")
        app.set_name_order()
        lucky = [r for r in app.rows if r.path.endswith("Get Lucky - Daft Punk.wav")][0]
        assert (lucky.title, lucky.artist) == ("Daft Punk", "Get Lucky") and not lucky.composers
        assert silvia.title == "Silvia Coleman"                            # a mano: resta
        assert "invertiti 1 brani" in app.v_status.get()
        assert mem.settings["nome_file"] == "at"
    finally:
        app.quit()


def test_inversione_automatica(tmp_path, monkeypatch):
    """File «Titolo - Artista» letto come «Artista - Titolo»: non si trova, si prova al contrario,
    si trova e titolo e artista vengono scambiati (giallo, da controllare)."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    pytest.importorskip("mutagen")
    music = tmp_path / "musica"
    music.mkdir()
    _wav(music / "Get Lucky - Daft Punk.wav")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        row = app.rows[0]
        assert (row.title, row.artist) == ("Daft Punk", "Get Lucky")       # letto al contrario
        app.search()
        _pump(root, lambda: not app.busy)
        assert (row.title, row.artist) == ("Get Lucky", "Daft Punk")
        assert row.composers and row.level == "giallo" and "invertiti nel nome" in row.note
        assert row.name_order == "mano"
        assert app.tree.item(str(id(row)), "values")[1] == "Get Lucky"
    finally:
        app.quit()


def _jpeg(color, size=(600, 600)):
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


def test_finestra_scegli_copertina(tmp_path):
    pytest.importorskip("PIL")
    from bordero import gui, musicbrainz
    from bordero.store import Memory, Row
    from fake_mb import FakeFetch
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        found = [{"data": _jpeg("red"), "source": "Cover Art Archive"},
                 {"data": _jpeg("navy", (500, 500)), "source": "Cover Art Archive"},
                 {"data": _jpeg("orange", (1200, 1200)), "source": "Discogs"}]
        row = Row(path="x.wav", title="Get Lucky", artist="Daft Punk")
        w = app._cover_dialog(row, found, _jpeg("gray"), 1, 3)
        root.update()
        assert w._use.cget("text") == "Sostituisci con questa" and len(w._imgs) == 4
        assert all(i is not None for i in w._imgs)                   # miniature vere (Pillow)
        _shot(w, "scegli_copertina.png")
        for b in (w._use, w._skip, w._stop):                         # pulsanti interi
            assert b.winfo_width() >= b.winfo_reqwidth()
        radios = [c for c in w.winfo_children()[0].winfo_children()[-1].winfo_children()
                  if isinstance(c, gui.tk.Radiobutton)]
        assert len(radios) == 3 and "1200×1200" in radios[2].cget("text")
        radios[2].invoke()
        w._use.invoke()
        assert w._result["r"] == 2
        w2 = app._cover_dialog(row, found, None, 0, 1)
        assert w2._use.cget("text") == "Usa questa" and not hasattr(w2, "_stop")
        w2._skip.invoke()
        assert w2._result["r"] is None
    finally:
        app.quit()


def test_aggiungi_copertina_ai_selezionati(tmp_path, monkeypatch):
    """Tasto destro → «Aggiungi copertina…»: si sceglie tra quelle trovate e si sostituisce
    quella che c'era."""
    pytest.importorskip("mutagen")
    pytest.importorskip("PIL")
    from bordero import covers, gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    music = tmp_path / "musica"
    music.mkdir()
    a = str(_wav(music / "01 - Daft Punk - Get Lucky.wav"))
    old, red, navy = _jpeg("gray"), _jpeg("red"), _jpeg("navy")
    covers.write_cover(a, old)
    monkeypatch.setattr(covers, "fetch_image", lambda url, headers=None:
                        red if "rel-ram" in url else navy if "rel-bootleg" in url else None)
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    asked = []

    def choose(row, found, current, i, n):
        asked.append((row.title, [f["data"] for f in found], current, i, n))
        return 1
    app.choose_cover = choose
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        row = app.rows[0]
        assert row.has_cover
        app.tree.selection_set(str(id(row)))
        root.update()
        assert "Aggiungi copertina" in app.row_menu.entrycget(8, "label")
        app.row_menu.invoke(8)
        _pump(root, lambda: not app.busy)
        assert asked == [("Get Lucky", [red, navy], old, 0, 1)]     # ufficiale prima, e l'attuale
        assert covers.read_cover(a) == navy                         # sostituita con la scelta
        assert "Copertine aggiunte: 1 su 1" in app.v_status.get()
    finally:
        app.quit()


def test_copertine_altro_chiede_se_piu_di_una(tmp_path, monkeypatch):
    pytest.importorskip("mutagen")
    pytest.importorskip("PIL")
    from bordero import covers, gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    music = tmp_path / "musica"
    music.mkdir()
    a = str(_wav(music / "01 - Daft Punk - Get Lucky.wav"))
    red, navy = _jpeg("red"), _jpeg("navy")
    monkeypatch.setattr(covers, "fetch_image", lambda url, headers=None:
                        red if "rel-ram" in url else navy if "rel-bootleg" in url else None)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    asked = []
    app.choose_cover = lambda row, found, current, i, n: asked.append((len(found), current)) or 1
    try:
        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **k: str(music))
        app.add_folder()
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        app.add_covers()
        _pump(root, lambda: not app.busy)
        assert asked == [(2, None)] and covers.read_cover(a) == navy
    finally:
        app.quit()


def test_apri_playlist_m3u(tmp_path, monkeypatch):
    """«o Lista» con una playlist: i file che ci sono si leggono dai tag, gli altri dalla
    playlist."""
    pytest.importorskip("mutagen")
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_tags import _wav
    music = tmp_path / "musica"
    music.mkdir()
    _wav(music / "01 - Daft Punk - Get Lucky.wav")
    p = music / "serata.m3u8"
    p.write_text("#EXTM3U\n01 - Daft Punk - Get Lucky.wav\n"
                 "#EXTINF:300,Robin S - Show Me Love\nC:\\altro pc\\show me love.mp3\n",
                 encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        lucky, robin = app.rows
        assert (lucky.title, lucky.artist) == ("Get Lucky", "Daft Punk")
        assert lucky.path.endswith(".wav") and robin.path.startswith("csv:")
        assert (robin.title, robin.artist) == ("Show Me Love", "Robin S")
        assert "2 brani letti dalla lista" in app.v_status.get()
        assert app.v_folders.get() == "Lista: " + str(p)
    finally:
        app.quit()


def test_apri_rekordbox_xml_sceglie_playlist(tmp_path, monkeypatch):
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_playlists import RB
    p = tmp_path / "rekordbox.xml"
    p.write_text(RB, encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    seen = {}

    def click():
        w = app._playlist_win
        root.update()
        seen["items"] = w._lb.get(0, "end")
        _shot(w, "scegli_playlist.png")
        w._lb.selection_clear(0, "end")
        w._lb.selection_set(1)
        w._ok.invoke()
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        root.after(300, click)
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        assert seen["items"] == ("Sabato   (2 brani)", "Cartella / Domenica   (2 brani)")
        assert [r.title for r in app.rows] == ["We Come 1", "Get Lucky"]
    finally:
        app.quit()


def test_aspetto_windows_98(tmp_path, monkeypatch):
    """Altro → Aspetto: Windows 98 (grigio, in rilievo, senza emoji), alla prossima apertura."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    p = tmp_path / "serata.csv"
    p.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Brano ignoto;Nessuno\n", encoding="utf-8")
    mem = Memory(str(tmp_path / "mem.json"))
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        infos = []
        monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: infos.append(a))
        app.v_theme.set("win98")
        app.set_theme()
        assert mem.settings["aspetto"] == "win98" and "riapri" in infos[0][1]
    finally:
        app.quit()
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        root.geometry("1100x520")
        assert gui.ttk.Style(root).theme_use() == "classic" and gui.C["bg"] == "#c0c0c0"
        assert app.btn_search.cget("text") == "2 Cerca autori"
        assert app.btn_save.cget("text") == "3 Salva lista"
        assert gui.App.SEARCH_TEXT == "2  🔍 Cerca autori"            # l'altro aspetto non cambia
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 2)
        app.search()
        _pump(root, lambda: not app.busy)
        app.tree.selection_set(app.tree.get_children()[0])
        root.update()
        _shot(root, "aspetto_win98.png")
        assert app.btn_search.cget("text") == "2 Cerca autori"
    finally:
        app.quit()
    mem.settings["aspetto"] = "scuro"                              # e si torna indietro
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        assert gui.ttk.Style(root).theme_use() == "clam" and gui.C["bg"] == "#1e2128"
        assert app.btn_search.cget("text") == gui.App.SEARCH_TEXT
    finally:
        app.quit()


def test_piu_liste_in_una(tmp_path, monkeypatch):
    """«o Lista» con più file: una sola lista; i doppioni tra liste diverse restano (passaggi
    contati); «Aggiungi un'altra lista…» aggiunge senza ripartire da zero."""
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    a = tmp_path / "prima.csv"
    a.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Volare;Modugno\n", encoding="utf-8")
    b = tmp_path / "seconda.m3u8"
    b.write_text("#EXTINF:1,Robin S - Show Me Love\nx.mp3\n#EXTINF:1,Daft Punk - Get Lucky\ny.mp3\n",
                 encoding="utf-8")
    c = tmp_path / "terza.csv"
    c.write_text("#;Title;Artist\n1;Finally;Ce Ce Peniston\n", encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(a), str(b)))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 4)
        assert [r.title for r in app.rows] == ["Get Lucky", "Volare", "Show Me Love", "Get Lucky"]
        assert len(app.tree.get_children()) == 4 and app.rows[0] is not app.rows[3]
        assert app.v_folders.get() == "Liste: 2 file (prima.csv, seconda.m3u8)"
        assert "4 brani letti da 2 liste" in app.v_status.get()
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(c),))
        app.add_list()
        _pump(root, lambda: not app.busy and len(app.rows) == 5)
        assert app.rows[-1].title == "Finally" and "aggiunti" in app.v_status.get()
        assert app.v_folders.get() == "Liste: 3 file (prima.csv, seconda.m3u8, terza.csv)"
        app.search()
        _pump(root, lambda: not app.busy)
        lucky = [r for r in app.rows if r.title == "Get Lucky"]
        assert len(lucky) == 2 and all(r.composers for r in lucky)    # tutti e due trovati
        app.open_csv()                                                 # «o Lista»: da zero
        _pump(root, lambda: not app.busy and len(app.rows) == 1)
        assert app.v_folders.get() == "Lista: " + str(c)
    finally:
        app.quit()


def test_doppioni_tieni_o_elimina(tmp_path, monkeypatch):
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    a = tmp_path / "prima.csv"
    a.write_text("#;Title;Artist\n1;Get Lucky;Daft Punk\n2;Volare;Modugno\n", encoding="utf-8")
    b = tmp_path / "seconda.m3u8"
    b.write_text("#EXTINF:1,Robin S - Show Me Love\nx.mp3\n#EXTINF:1,Daft Punk - Get Lucky\ny.mp3\n",
                 encoding="utf-8")
    mem = Memory(str(tmp_path / "mem.json"))
    root = _tk()
    app = gui.App(root, memory=mem, client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))
    try:
        assert app.v_dups.get() == "tieni"
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(a), str(b)))
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 4)
        app.v_dups.set("elimina")                         # subito: il secondo Get Lucky se ne va
        app.set_dups()
        assert [r.title for r in app.rows] == ["Get Lucky", "Volare", "Show Me Love"]
        assert "Doppioni eliminati: 1" in app.v_status.get() and mem.settings["doppioni"] == "elimina"
        assert [str(app.tree.set(str(id(r)), "n")) for r in app.rows] == ["1", "2", "3"]
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(b),))
        app.add_list()                                    # niente di nuovo da aggiungere
        root.update()
        assert len(app.rows) == 3 and "Nessun brano nuovo" in app.v_status.get()
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(a), str(b)))
        app.open_csv()                                    # da zero, già senza doppioni
        _pump(root, lambda: not app.busy and len(app.rows) == 3)
        app.v_dups.set("tieni")
        app.set_dups()
        assert "prossime liste" in app.v_status.get()
    finally:
        app.quit()


def test_rekordbox_piu_playlist(tmp_path, monkeypatch):
    from bordero import gui, musicbrainz
    from bordero.store import Memory
    from fake_mb import FakeFetch
    from test_playlists import RB
    p = tmp_path / "rekordbox.xml"
    p.write_text(RB, encoding="utf-8")
    root = _tk()
    app = gui.App(root, memory=Memory(str(tmp_path / "mem.json")),
                  client=musicbrainz.Client(None, fetch=FakeFetch(), interval=0))

    def click():
        w = app._playlist_win
        root.update()
        w._lb.selection_set(0, "end")                   # tutte e due
        w._ok.invoke()
    try:
        monkeypatch.setattr(gui.filedialog, "askopenfilenames", lambda **k: (str(p),))
        root.after(300, click)
        app.open_csv()
        _pump(root, lambda: not app.busy and len(app.rows) == 4)
        assert [r.title for r in app.rows] == ["Show Me Love", "Get Lucky", "We Come 1", "Get Lucky"]
        assert len(app.tree.get_children()) == 4
    finally:
        app.quit()
