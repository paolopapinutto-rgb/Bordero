"""Testi, ricerca su MusicBrainz (con risposte finte), memoria ed export."""
import csv
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from bordero import export, musicbrainz  # noqa: E402
from bordero.store import Memory, Row  # noqa: E402
from bordero.text import (clean_title, from_filename, join_names, main_artist, similarity,  # noqa: E402
                          split_names)
from fake_mb import FakeFetch  # noqa: E402


def test_text_helpers():
    assert clean_title("Get Lucky (Radio Edit)") == "Get Lucky"
    assert clean_title("Insomnia - Monster Mix") == "Insomnia"
    assert clean_title("Blue (Da Ba Dee) [Gabry Ponte Remix]") == "Blue (Da Ba Dee)"
    assert clean_title("Song feat. Someone") == "Song"
    assert main_artist("Daft Punk feat. Pharrell Williams") == "Daft Punk"
    assert main_artist("Bob Sinclar & Steve Edwards") == "Bob Sinclar"
    assert similarity("Nel blu dipinto di blu", "Nel blu, dipinto di blu") == 1.0
    assert similarity("Perché", "perche") == 1.0
    assert similarity("Get Lucky", "Get Lucky radio edit") >= 0.9
    assert similarity("Get Lucky", "Around the World") < 0.5
    assert from_filename("/m/01 - Daft Punk - Get Lucky.mp3") == ("Daft Punk", "Get Lucky")
    assert from_filename("/m/A2_Titolo strano.flac") == ("", "Titolo strano")
    assert join_names(["A", "a", " B ", ""]) == "A, B"
    assert split_names("A, B; C / D") == ["A", "B", "C", "D"]


def _client(tmp_path=None):
    fetch = FakeFetch()
    cache = str(tmp_path / "cache.json") if tmp_path else None
    return musicbrainz.Client(cache, fetch=fetch, interval=0), fetch


def test_lookup_writers_and_skips_versions_without_credits():
    c, fetch = _client()
    res = musicbrainz.lookup(c, "Get Lucky (Radio Edit)", "Daft Punk feat. Pharrell Williams", 248)
    # la versione radio non ha l'opera collegata: si usa la registrazione vicina che ce l'ha
    assert res["composers"] == ["Thomas Bangalter", "Guy-Manuel de Homem-Christo",
                                "Pharrell Williams", "Nile Rodgers"]
    assert res["lyricists"] == [] and res["iswc"] == "T-912.010.736-5"
    assert res["mb_recording"] == "rec-lucky" and 0.5 < res["confidence"] <= 1
    assert all("User-Agent" not in u for u in fetch.urls)          # solo URL nella finta


def test_lookup_composer_and_lyricists():
    c, _ = _client()
    res = musicbrainz.lookup(c, "Nel blu dipinto di blu", "Domenico Modugno", 211)
    assert res["composers"] == ["Domenico Modugno"]
    assert res["lyricists"] == ["Franco Migliacci", "Domenico Modugno"]
    assert res["confidence"] >= 0.85 and res["work_title"] == "Nel blu, dipinto di blu"


def test_lookup_by_musicbrainz_id_from_tags():
    c, fetch = _client()
    res = musicbrainz.lookup(c, "qualsiasi", "", 0, mb_recording="rec-volare")
    assert res["confidence"] == 1.0 and res["composers"] == ["Domenico Modugno"]
    assert len(fetch.urls) == 1                       # nessuna ricerca, solo il dettaglio


def test_lookup_not_found_and_without_credits():
    c, _ = _client()
    res = musicbrainz.lookup(c, "Brano inesistente", "Nessuno", 100)
    assert res["composers"] == [] and "non trovato" in res["note"]
    res = musicbrainz.lookup(c, "Untitled", "Unknown Artist", 300)
    assert res["composers"] == [] and "senza autori" in res["note"]


def test_lookup_by_work_when_recordings_have_no_credits():
    c, _ = _client()
    res = musicbrainz.lookup(c, "'O sole mio", "Luciano Pavarotti", 180)
    assert res["composers"] == ["Eduardo di Capua"] and res["lyricists"] == ["Giovanni Capurro"]
    # trovata solo per titolo (l'interprete non è l'autore): da controllare, giallo
    assert res["confidence"] < 0.85 and "opera" in res["note"]


def test_cache_avoids_second_request(tmp_path):
    c, fetch = _client(tmp_path)
    musicbrainz.lookup(c, "Nel blu dipinto di blu", "Domenico Modugno", 211)
    n = len(fetch.urls)
    c.save()
    c2 = musicbrainz.Client(str(tmp_path / "cache.json"), fetch=fetch, interval=0)
    musicbrainz.lookup(c2, "Nel blu dipinto di blu", "Domenico Modugno", 211)
    assert len(fetch.urls) == n                       # tutto dalla memoria su disco


def test_rate_limit_waits_between_requests():
    import time
    fetch = FakeFetch()
    c = musicbrainz.Client(None, fetch=fetch, interval=0.3)
    t0 = time.monotonic()
    musicbrainz.lookup(c, "Nel blu dipinto di blu", "Domenico Modugno", 211)   # 2 richieste
    assert time.monotonic() - t0 >= 0.25        # orologio di Windows: ±16 ms


def test_503_is_retried(monkeypatch):
    import urllib.error
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 503, "slow down", {}, None)
        return {"recordings": []}
    monkeypatch.setattr(musicbrainz.time, "sleep", lambda s: None)
    c = musicbrainz.Client(None, fetch=flaky, interval=0)
    assert musicbrainz.search(c, "x", "") == []
    assert len(calls) == 2


def test_row_levels_and_memory(tmp_path):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x" * 10)
    st = os.stat(f)
    r = Row(path=str(f), title="T", mtime=st.st_mtime, size=st.st_size)
    assert r.level == "rosso"
    r.composers, r.source, r.confidence = ["A"], "MusicBrainz", 0.7
    assert r.level == "giallo"
    r.confidence = 0.9
    assert r.level == "verde"
    m = Memory(str(tmp_path / "mem.json"))
    m.put(r)
    m.save()
    m2 = Memory(str(tmp_path / "mem.json"))
    assert m2.get(str(f)).composers == ["A"]
    f.write_bytes(b"y" * 20)                       # file cambiato: la memoria non vale più
    assert m2.get(str(f)) is None


def _rows():
    return [Row(path="/m/01 lucky.mp3", title="Get Lucky", artist="Daft Punk", duration=369,
                composers=["Thomas Bangalter", "Nile Rodgers"], source="MusicBrainz", confidence=0.9,
                iswc="T-912.010.736-5"),
            Row(path="/m/02 blu.flac", title="Nel blu, dipinto di blu", artist="Domenico Modugno",
                duration=211, composers=["Domenico Modugno"], lyricists=["Franco Migliacci"],
                source="tag"),
            Row(path="/m/03 ignoto.wav", title="Untitled", note="non trovato su MusicBrainz")]


def test_export_csv_txt(tmp_path):
    p = export.save(_rows(), str(tmp_path / "lista.csv"))
    raw = open(p, "rb").read()
    assert raw.startswith(b"\xef\xbb\xbf")          # BOM per Excel
    rows = list(csv.reader(open(p, encoding="utf-8-sig"), delimiter=";"))
    assert rows[0][:6] == export.COLUMNS[:6]
    assert rows[1][1] == "Get Lucky" and rows[1][2] == "Thomas Bangalter, Nile Rodgers"
    assert rows[2][3] == "Franco Migliacci" and rows[2][5] == "3:31"
    t = export.save(_rows(), str(tmp_path / "lista.txt"))
    txt = open(t, encoding="utf-8").read()
    assert "2. Nel blu, dipinto di blu  (3:31)" in txt and "Autori del testo: Franco Migliacci" in txt


def test_export_xlsx_pdf(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    p = export.save(_rows(), str(tmp_path / "lista.xlsx"))
    ws = openpyxl.load_workbook(p)["Brani"]
    assert ws["B2"].value == "Get Lucky" and ws["C3"].value == "Domenico Modugno"
    assert ws.max_row == 4 and ws.freeze_panes == "A2"
    pytest.importorskip("reportlab")
    pdf = export.save(_rows() * 30, str(tmp_path / "lista.pdf"))
    data = open(pdf, "rb").read()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page") >= 3


def test_export_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        export.save(_rows(), str(tmp_path / "lista.doc"))


def test_memory_file_is_json(tmp_path):
    m = Memory(str(tmp_path / "m.json"))
    m.settings["cartelle"] = ["/x"]
    m.save()
    assert json.load(open(tmp_path / "m.json"))["impostazioni"]["cartelle"] == ["/x"]


# ------------------------------------------------------------------ liste CSV
from bordero import csvlist  # noqa: E402

ESEMPIO = os.path.join(os.path.dirname(__file__), "esempio_serata.csv")


def test_csv_cronologia_serata():
    """Cronologia di una serata: «#;Title;Artist», punto e virgola, spazi in fondo ai titoli."""
    rows = csvlist.read_csv(ESEMPIO)
    assert len(rows) == 37
    assert (rows[0].title, rows[0].artist) == ("Body Talk", "Imagination")
    assert rows[12].title == "Wot grid & Edit"                 # spazi doppi ridotti
    assert rows[-1].artist == "The Viper"
    assert all(r.from_csv and r.file_name == "" and r.level == "rosso" for r in rows)


def test_csv_lista_salvata_da_bordero(tmp_path):
    """La lista CSV salvata da Borderò si riapre con gli autori."""
    r = Row(path=str(tmp_path / "a.mp3"), title="Get Lucky", artist="Daft Punk",
            composers=["Thomas Bangalter", "Pharrell Williams"], lyricists=["Pharrell Williams"],
            source="MusicBrainz", confidence=0.95)
    out = str(tmp_path / "lista.csv")
    export.save([r], out)
    rows = csvlist.read_csv(out)
    assert len(rows) == 1 and rows[0].title == "Get Lucky" and rows[0].artist == "Daft Punk"
    assert rows[0].composers == ["Thomas Bangalter", "Pharrell Williams"]
    assert rows[0].lyricists == ["Pharrell Williams"]
    assert rows[0].source == "CSV" and rows[0].level == "verde"


def test_csv_virgole_italiano_doppioni(tmp_path):
    """Virgole, intestazioni in italiano, caratteri accentati di Windows, righe doppie e vuote."""
    p = tmp_path / "lista.csv"
    p.write_bytes("Titolo,Artista\nPerché no,Città Futura\n\nPerché  no,città futura\n,Senza titolo\n"
                  "Volare,Modugno\n".encode("cp1252"))
    rows = csvlist.read_csv(str(p))
    assert [(r.title, r.artist) for r in rows] == [("Perché no", "Città Futura"), ("Volare", "Modugno")]


def test_csv_senza_titolo(tmp_path):
    p = tmp_path / "lista.csv"
    p.write_text("Nome file;Durata\nx.mp3;3:00\n", encoding="utf-8")
    with pytest.raises(csvlist.CsvError) as e:
        csvlist.read_csv(str(p))
    assert "Nome file" in str(e.value)


def test_csv_memoria(tmp_path):
    """I brani da CSV vengono ricordati per titolo e artista, senza file audio."""
    mem = Memory(str(tmp_path / "mem.json"))
    r = csvlist.read_csv(ESEMPIO)[0]
    r.composers, r.source = ["Tony Swain"], "a mano"
    mem.put(r)
    mem.save()
    again = Memory(str(tmp_path / "mem.json")).get(csvlist.csv_key(" Body  Talk ", "IMAGINATION"))
    assert again is not None and again.composers == ["Tony Swain"]


@pytest.mark.parametrize("raw, clean", [
    ("Rock me Amadeus (salieri v.) custom", "Rock me Amadeus"),
    ("Africa grid&short Logic", "Africa"),
    ("Ole Oh grid & break Maxim", "Ole Oh"),
    ("Wot grid & Edit", "Wot"),
    ("Dont Cry Tonight Edit DjScoot", "Dont Cry Tonight"),
    ("The Wall 1&2 Parte", "The Wall"),
    ("The Darkside (Best Version)", "The Darkside"),
    ("Twisted World (The Viper Mashup Mix)", "Twisted World"),
    # titoli normali: non si toccano
    ("Edit Me Now", "Edit Me Now"),
    ("Intro", "Intro"),
    ("Break My Stride", "Break My Stride"),
    ("Customer Love", "Customer Love"),
    ("Another Brick in the Wall, Part 2", "Another Brick in the Wall, Part 2"),
    ("Summer of '69", "Summer of '69"),
])
def test_clean_title_note_dj(raw, clean):
    """Le note da DJ vengono tolte solo per cercare: nella lista il titolo resta com'è."""
    assert clean_title(raw) == clean


ENGINE = os.path.join(os.path.dirname(__file__), "esempio_engine.csv")


def test_csv_engine_dj_righe_scorse():
    """Cronologia di Engine DJ: i campi con «;» non sono tra virgolette e le righe scorrono.
    Si riallineano sulle colonne Length/BPM; genere ed etichetta non diventano compositori."""
    rows = csvlist.read_csv(ENGINE)
    by_title = {r.title: r for r in rows}
    assert len(rows) == 19                                     # niente riga «v» in fondo
    assert all(r.composers == [] and r.level == "rosso" for r in rows)
    assert by_title["Movin' To The Sun (Extended Mix)"].artist == "Ultra Nate, Hugel, Imael Angel"
    assert by_title["Like a Prayer (Afro House)"].artist == "Josh Fawaz"
    assert by_title["Pretty Face custom edit"].artist == "Styloo"
    assert by_title["Tonight edit"].artist == "Ken Laszlo"
    assert by_title["Take Me up (Gotta Get up)"].artist == "Ralphi Rosario, Topic"
    assert by_title["Feel It"].artist == "The Tamperer, Maya"
    assert by_title["Feel My Body"].artist == "Frank O Moiraghi feat.Amnesia"
    assert by_title["Plastic Dreams"].album == "Dance 1992"
    horny = next(r for r in rows if r.title.startswith("Mousse T"))
    assert horny.artist == "DJ DeeN" and clean_title(horny.title) == "Mousse T vs. Hot 'N' Juicy Horny"


def test_csv_compositori_solo_se_allineati(tmp_path):
    """Una riga allineata porta i compositori; una scorsa con l'anno fuori posto no."""
    p = tmp_path / "lista.csv"
    p.write_text("#;Title;Artist;Album;Length;BPM;Genre;Label;Composer;Remixer;Year\n"
                 "1;Volare;Modugno;Best;200;120;Pop;RCA;Domenico Modugno, Franco Migliacci;;1958\n"
                 "2;Brano;Artista;Album;180;125;House;Etichetta; Altra;Nome Falso;;2020\n",
                 encoding="utf-8")
    rows = csvlist.read_csv(str(p))
    assert rows[0].composers == ["Domenico Modugno", "Franco Migliacci"] and rows[0].level == "verde"
    assert rows[1].composers == [] and rows[1].artist == "Artista"


@pytest.mark.parametrize("raw, clean", [
    ("Africa grid&short Logic", "Africa"),
    ("Living on my own grid&edit", "Living on my own"),
    ("Hypnotic Tango grid", "Hypnotic Tango"),
    ("Pretty Face custom edit", "Pretty Face"),
    ("Take Me up (Gotta Get up) (128kbit_AAC) Suona Meglio", "Take Me up (Gotta Get up)"),
    ("Feeling Good (Extended Mix)", "Feeling Good"),
    ("Mousse T vs. Hot 'N' Juicy Horny (Mousse T's Extended Mix) **HQ Audio**",
     "Mousse T vs. Hot 'N' Juicy Horny"),
    ("Edit Me Now", "Edit Me Now"),                 # mai la prima parola
    ("Grid", "Grid"),                               # se non resta niente, com'era
    ("Body Talk", "Body Talk"),
])
def test_filtro_file_lista(raw, clean):
    from bordero.text import DEFAULT_FILTER_WORDS, filter_title
    assert filter_title(raw, DEFAULT_FILTER_WORDS) == clean


def test_filtro_solo_parole():
    from bordero.text import filter_title
    assert filter_title("Feeling Good (Extended Mix) beatgrid", ["beatgrid"], versions=False) == \
        "Feeling Good (Extended Mix)"


def test_musicbrainz_occupato_aspetta_e_riprova():
    """503: si aspetta quanto dice il sito (o sempre di più) e si riprova; si rallenta."""
    from fake_mb import BusyFetch
    f = BusyFetch(times=2, retry_after="3")
    c = musicbrainz.Client(None, fetch=f, interval=0)
    waits = []
    c.sleep = waits.append
    res = musicbrainz.lookup(c, "Get Lucky", "Daft Punk")
    busy = [w for w in waits if w >= 5]                        # le altre sono il rallentamento
    assert res["composers"] and busy == [5.0, 10.0]            # Retry-After 3 < attesa minima
    assert c.interval > 0                                      # da qui in poi più lento


def test_musicbrainz_sempre_occupato():
    from fake_mb import BusyFetch
    c = musicbrainz.Client(None, fetch=BusyFetch(words=["get lucky"], retry_after="90"), interval=0)
    waits = []
    c.sleep = waits.append
    with pytest.raises(musicbrainz.BusyError) as e:
        musicbrainz.lookup(c, "Get Lucky", "Daft Punk")
    busy = [w for w in waits if w >= 5]
    assert "occupato" in str(e.value) and len(busy) == 4 and max(busy) == 60.0
