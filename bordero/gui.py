"""Finestra di Borderò: cartelle → brani con autori → lista salvabile."""
import dataclasses
import os
import queue
import subprocess
import sys
import threading
import time
import re
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import (APP_NAME, __version__, archive, covers, csvlist, discogs, export, gemini, genius,
               playlists,
               musicbrainz, updater)
from .store import Memory, Row, data_dir, row_from_tags
from .tags import read_tags, scan
from .text import DEFAULT_FILTER_WORDS, filter_title, fmt_duration, join_names, norm, split_names

# archivio delle opere SIAE: la ricerca si fa a mano (il sito non permette ricerche
# automatiche), l'app copia il titolo da incollare
SIAE_URL = "https://servizionline.siae.it/it/archivioOpere"
MB_URL = "https://musicbrainz.org/recording/"

# due aspetti: «scuro» (quello di sempre) e «win98» (grigio, pulsanti in rilievo, come Windows
# 98). Si sceglie da Altro → Aspetto; C, FAMILY, F e F_BOLD vengono impostati all'avvio.
DARK = dict(bg="#1e2128", panel="#272b33", field="#2f343e", fg="#e6e6e6", dim="#9aa3b2",
            accent="#ff8c42", accent_hi="#ffa565", accent_fg="#1a1a1a", sel="#3d6fd6",
            green="#3ddc97", yellow="#ffd166", red="#ff5c5c", btn="#353b46", btn_hi="#434a57",
            link="#8fb3ff", current="#4a3a22", list_bg="#272b33", pick="#3d6fd6")
WIN98 = dict(bg="#c0c0c0", panel="#c0c0c0", field="#ffffff", fg="#000000", dim="#808080",
             accent="#c0c0c0", accent_hi="#d4d0c8", accent_fg="#000000", sel="#000080",
             green="#007a00", yellow="#8a6a00", red="#c00000", btn="#c0c0c0", btn_hi="#d4d0c8",
             link="#0000ff", current="#ffffcc", list_bg="#ffffff", pick="#a6caf0")
THEMES = {"scuro": DARK, "win98": WIN98}
C = dict(DARK)
_DARK_FAMILY = "Segoe UI" if sys.platform.startswith("win") else (
    "Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans")
FAMILY = _DARK_FAMILY
F = (FAMILY, 10)
F_BOLD = (FAMILY, 10, "bold")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")


def _apply_theme(root, name):
    """Imposta colori e caratteri dell'aspetto scelto (prima di costruire la finestra)."""
    global FAMILY, F, F_BOLD
    C.clear()
    C.update(THEMES.get(name, DARK))
    if name == "win98":
        try:
            have = set(tkfont.families(root))
        except tk.TclError:
            have = set()
        FAMILY = next((f for f in ("Microsoft Sans Serif", "MS Sans Serif", "Tahoma", "Arial",
                                   "Helvetica", "DejaVu Sans") if f in have), _DARK_FAMILY)
        size = 9 if sys.platform.startswith("win") else 11 if sys.platform == "darwin" else 9
    else:
        FAMILY, size = _DARK_FAMILY, 10
    F = (FAMILY, size)
    F_BOLD = (FAMILY, size, "bold")


SOURCE_NAMES = {"dg": "Discogs", "mb": "MusicBrainz", "gn": "Genius", "ai": "Gemini"}


def _short_reason(text):
    """Il motivo, in breve, per il menu «Fonti»: la prima frase dell'errore."""
    first = str(text).strip().split("\n")[0]
    return first if len(first) <= 90 else first[:87] + "…"


class App:
    def __init__(self, root, memory=None, client=None, auto_update=None):
        # controllo degli aggiornamenti all'avvio: sì nell'app vera, no nei test
        auto_update = memory is None if auto_update is None else auto_update
        self.root = root
        root.title(f"{APP_NAME} {__version__} – Autori dei brani")
        self.memory = memory or Memory()
        self.theme = self.memory.settings.get("aspetto", "scuro")
        _apply_theme(root, self.theme)
        if self.theme == "win98":               # niente emoji nei pulsanti, come nel 1998
            self.SEARCH_TEXT = self._t(App.SEARCH_TEXT)
            self.STOP_TEXT = self._t(App.STOP_TEXT)
        root.configure(bg=C["bg"])
        root.minsize(820, 560)
        self.client = client or musicbrainz.Client(os.path.join(data_dir(), "musicbrainz_cache.json"))
        self.dg_fetch = None              # per i test: risposte finte di Discogs
        self.genius_fetch = None          # per i test: risposte finte di Genius
        self.gn = None
        # archivio dei brani confermati a mano (accanto alla memoria: nei test, nella sua cartella)
        self.archive = archive.Archive(os.path.join(os.path.dirname(self.memory.path), "archivio.json")
                                       if memory is not None else None)
        self.archive.import_memory(self.memory)     # conferme già fatte, anche prima dell'archivio
        self.gemini_fetch = None          # per i test: risposte finte di Gemini
        self.update_fetch = None          # per i test: risposte finte di GitHub
        self.update_opener = None
        self._gemini = None
        self._search_as = {}              # id(brano) → (titolo, artista) da usare nella ricerca
        self.dg = None
        self._make_discogs()
        self.rows = []
        # all'avvio la lista è vuota; «Apri cartella» parte dall'ultima cartella usata
        self.folders = []
        self.lists = []                # liste aperte con «o Lista» / «Aggiungi un'altra lista»
        old = self.memory.settings.get("cartelle", [])
        self.last_dir = self.memory.settings.get("ultima_cartella", "") or (old[-1] if old else "")
        self.last_csv_dir = self.memory.settings.get("ultima_cartella_csv", "")
        self.ui_q = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self._style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.after(80, self._tick)
        if auto_update:
            root.after(2500, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------------ aspetto
    def _t(self, text):
        """Il testo di un pulsante: nell'aspetto Windows 98 senza emoji."""
        if self.theme != "win98":
            return text
        return " ".join(_EMOJI.sub("", text).replace("■", "").split())

    def _style(self):
        st = ttk.Style(self.root)
        if self.theme == "win98":
            self._style_win98(st)
            return
        st.theme_use("clam")
        st.configure(".", background=C["bg"], foreground=C["fg"], font=F, fieldbackground=C["field"])
        st.configure("TFrame", background=C["bg"])
        st.configure("Panel.TFrame", background=C["panel"])
        st.configure("TLabel", background=C["bg"], foreground=C["fg"])
        st.configure("Panel.TLabel", background=C["panel"])
        st.configure("Dim.TLabel", background=C["bg"], foreground=C["dim"])
        st.configure("PDim.TLabel", background=C["panel"], foreground=C["dim"])
        st.configure("TButton", background=C["btn"], foreground=C["fg"], padding=(10, 5),
                     borderwidth=1, width=-6)
        st.map("TButton", background=[("active", C["btn_hi"]), ("disabled", C["panel"])],
               foreground=[("disabled", C["dim"])])
        st.configure("Accent.TButton", background=C["accent"], foreground=C["accent_fg"], font=F_BOLD)
        st.map("Accent.TButton", background=[("active", C["accent_hi"]), ("disabled", C["panel"])])
        st.configure("TCheckbutton", background=C["bg"], foreground=C["fg"])
        st.map("TCheckbutton", background=[("active", C["bg"])])
        st.configure("TEntry", fieldbackground=C["field"], foreground=C["fg"], insertcolor=C["fg"])
        st.configure("Treeview", background=C["field"], fieldbackground=C["field"], foreground=C["fg"],
                     rowheight=24, borderwidth=0)
        st.configure("Treeview.Heading", background=C["panel"], foreground=C["fg"], font=F_BOLD,
                     relief="flat")
        st.map("Treeview", background=[("selected", C["sel"])], foreground=[("selected", "#ffffff")])
        st.configure("TProgressbar", background=C["accent"], troughcolor=C["panel"])
        st.configure("Link.TLabel", background=C["panel"], foreground=C["link"],
                     font=(FAMILY, 9, "underline"))
        st.configure("TMenubutton", background=C["bg"], foreground=C["fg"], padding=(10, 5),
                     arrowcolor=C["dim"])
        st.map("TMenubutton", background=[("active", C["btn"])])

    def _style_win98(self, st):
        """Aspetto Windows 98: grigio, bordi in rilievo (bianco in alto a sinistra, grigio scuro
        in basso a destra), selezione blu scuro, liste bianche."""
        st.theme_use("classic")
        g, white, dark = C["bg"], "#ffffff", "#808080"
        st.configure(".", background=g, foreground="#000000", font=F, fieldbackground=white,
                     lightcolor=white, darkcolor=dark, bordercolor="#000000",
                     selectbackground=C["sel"], selectforeground=white, highlightthickness=0)
        st.configure("TFrame", background=g)
        st.configure("Panel.TFrame", background=g)
        st.configure("TLabel", background=g, foreground="#000000")
        st.configure("Panel.TLabel", background=g)
        st.configure("Dim.TLabel", background=g, foreground="#404040")
        st.configure("PDim.TLabel", background=g, foreground="#404040")
        st.configure("TButton", background=g, foreground="#000000", padding=(8, 3),
                     relief="raised", borderwidth=2, width=-6, shiftrelief=1)
        st.map("TButton", relief=[("pressed", "sunken")], foreground=[("disabled", dark)],
               background=[("active", g)])
        st.configure("Accent.TButton", font=F_BOLD, borderwidth=3)
        st.map("Accent.TButton", relief=[("pressed", "sunken")], background=[("active", g)])
        st.configure("TCheckbutton", background=g, foreground="#000000", indicatorrelief="sunken",
                     indicatorbackground=white, indicatordiameter=12)
        st.map("TCheckbutton", background=[("active", g)],
               indicatorbackground=[("pressed", g), ("selected", white)])
        st.configure("TEntry", fieldbackground=white, foreground="#000000", relief="sunken",
                     borderwidth=2, insertcolor="#000000")
        st.configure("Treeview", background=white, fieldbackground=white, foreground="#000000",
                     rowheight=22, borderwidth=2, relief="sunken")
        st.configure("Treeview.Heading", background=g, foreground="#000000", font=F,
                     relief="raised", borderwidth=2)
        st.map("Treeview", background=[("selected", C["sel"])], foreground=[("selected", white)])
        st.configure("TProgressbar", background=C["sel"], troughcolor=white, borderwidth=2,
                     relief="sunken")
        st.configure("Link.TLabel", background=g, foreground=C["link"], font=(FAMILY, 9, "underline"))
        st.configure("TMenubutton", background=g, foreground="#000000", padding=(8, 3),
                     relief="raised", borderwidth=2)
        st.map("TMenubutton", relief=[("pressed", "sunken")], background=[("active", g)])
        st.configure("TScrollbar", background=g, troughcolor="#e0e0e0", relief="raised",
                     borderwidth=2, arrowcolor="#000000")
        st.configure("TNotebook", background=g)
        st.configure("TNotebook.Tab", background=g, padding=(8, 2))
        st.configure("TLabelframe", background=g, relief="groove", borderwidth=2)
        st.configure("TLabelframe.Label", background=g, foreground="#000000")

    SEARCH_TEXT = "2  🔍 Cerca autori"

    # ------------------------------------------------------------------ fonti
    def _source_toggled(self, k):
        if self.v_src[k].get():                     # riaccesa a mano: il motivo non serve più
            self._src_why.pop(k, None)
        self._show_src_why()
        self._save_sources()

    def _show_src_why(self):
        why = [f"{SOURCE_NAMES[k]} spento: {self._src_why[k]}" for k in ("dg", "mb", "gn", "ai")
               if k in self._src_why and not self.v_src[k].get()]
        self.v_src_why.set(" · ".join(why))
        if not hasattr(self, "src_menu"):
            return
        for i, k in enumerate(("dg", "mb", "gn", "ai")):
            label = SOURCE_NAMES[k]
            if k == "ai":
                label += "   (corregge i nomi, serve la chiave)"
            if not self.v_src[k].get():
                label += f"   —   spento: {self._src_why[k]}" if k in self._src_why else "   —   spento"
            self.src_menu.entryconfigure(i, label=label)
        n = sum(not v.get() for v in self.v_src.values())
        self.btn_src.configure(text="Fonti" if not n else
                               f"⚠ Fonti ({n} {'spenta' if n == 1 else 'spente'})")
        self._fit_toolbar()

    def _fit_toolbar(self):
        """La finestra non si può stringere più dei pulsanti: nessuno resta tagliato."""
        if hasattr(self, "tb"):
            self.root.update_idletasks()
            self.root.minsize(max(820, self.tb.winfo_reqwidth()), 560)

    def _save_sources(self):
        self.memory.settings["fonti_spente"] = [k for k in ("dg", "mb", "gn")
                                                if not self.v_src[k].get()]
        self.memory.settings["fonti_motivo"] = dict(self._src_why)
        self.memory.settings["gemini_auto"] = bool(self.v_ai.get())

    def _switch_off(self, k, why):
        """Una fonte si è bloccata: si spegne, si dice perché (nel menu «Fonti» e con un
        avviso) e la ricerca continua con le altre. Va chiamata nel thread di Tk."""
        self._src_why[k] = f"{why} ({time.strftime('%H:%M')})"
        self.v_src[k].set(False)                    # (chiama _source_toggled)
        self._show_src_why()
        self._save_sources()
    STOP_TEXT = "■  Ferma"

    def _build(self):
        r = self.root
        # fonti di ricerca: si spengono da sole quando si bloccano (con il motivo)
        self.v_ai = tk.BooleanVar(value=self.memory.settings.get("gemini_auto", True))
        off = set(self.memory.settings.get("fonti_spente", []))
        self.v_src = {k: tk.BooleanVar(value=k not in off) for k in ("dg", "mb", "gn")}
        self.v_src["ai"] = self.v_ai
        self._src_why = {k: v for k, v in self.memory.settings.get("fonti_motivo", {}).items()
                         if k in off or (k == "ai" and not self.v_ai.get())}
        self.v_src_why = tk.StringVar()
        # i tre passi, in ordine: apri, cerca, salva; il resto sta nel menu «Altro»
        tb = ttk.Frame(r, padding=(8, 8, 8, 6))
        tb.pack(fill="x")
        self.tb = tb
        first = ttk.Button(tb, text=self._t("1  📁 Apri cartella"), style="Accent.TButton",
                           command=self.open_folder)
        first.pack(side="left")
        ttk.Button(tb, text=self._t("o  📄 Lista"), command=self.open_csv).pack(side="left", padx=(4, 0))
        self.btn_search = ttk.Button(tb, text=self.SEARCH_TEXT, command=self._search_or_stop)
        self.btn_search.pack(side="left", padx=(8, 0))
        self.v_unchk = tk.BooleanVar(value=self.memory.settings.get("cerca_non_spuntati", False))
        ttk.Checkbutton(tb, text="+ non spuntati", variable=self.v_unchk).pack(side="left", padx=(6, 0))
        # «Fonti»: menu a tendina come «Altro», con le fonti di ricerca da accendere e spegnere
        self.btn_src = ttk.Menubutton(tb, text="Fonti")
        self.btn_src.pack(side="left", padx=(8, 0))
        self.src_menu = tk.Menu(self.btn_src, tearoff=False, bg=C["panel"], fg=C["fg"],
                                activebackground=C["sel"], activeforeground="#ffffff",
                                selectcolor=C["fg"], disabledforeground=C["dim"], font=F)
        for k in ("dg", "mb", "gn", "ai"):
            self.src_menu.add_checkbutton(label=SOURCE_NAMES[k], variable=self.v_src[k])
            self.v_src[k].trace_add("write", lambda *a, k=k: self._source_toggled(k))
        self.src_menu.add_separator()
        self.src_menu.add_command(label="Una fonte che si blocca si spegne da sola: qui vedi "
                                        "il motivo e la riaccendi", state="disabled")
        self.btn_src["menu"] = self.src_menu
        self.btn_save = ttk.Button(tb, text=self._t("3  💾 Salva lista"), command=self.save_list)
        self.btn_save.pack(side="left", padx=(8, 0))

        self.v_sub = tk.BooleanVar(value=self.memory.settings.get("sottocartelle", True))
        self.v_all = tk.BooleanVar(value=self.memory.settings.get("cerca_tutti", False))
        self.v_order = tk.StringVar(value=self.memory.settings.get("nome_file", "at"))
        self.v_dups = tk.StringVar(value=self.memory.settings.get("doppioni", "tieni"))
        self.v_dg = tk.StringVar()
        more = ttk.Menubutton(tb, text="Altro" if self.theme == "win98" else "⋯  Altro")
        more.pack(side="right", before=first)    # per primo: con la finestra stretta resta intero
        self.btn_more = more
        m = tk.Menu(more, tearoff=False, bg=C["panel"], fg=C["fg"], activebackground=C["sel"],
                    activeforeground="#ffffff", selectcolor=C["fg"], disabledforeground=C["dim"],
                    font=F)
        self._busy_items = []          # voci spente mentre l'app lavora

        def item(label, cmd, busy_off=True):
            m.add_command(label=label, command=cmd)
            if busy_off:
                self._busy_items.append(m.index("end"))
        item("📁  Aggiungi un'altra cartella…", self.add_folder)
        item("📄  Aggiungi un'altra lista…", self.add_list)
        item("Svuota la lista", self.clear)
        m.add_separator()
        item("🖼  Copertine…", self.add_covers)
        item("↻  Cerca di nuovo i selezionati", self.research_selected)
        m.add_separator()
        m.add_checkbutton(label="Anche le sottocartelle", variable=self.v_sub)
        m.add_checkbutton(label="Cerca anche i brani che hanno già gli autori nei tag",
                          variable=self.v_all)
        m.add_separator()
        m.add_command(label="Aspetto (alla prossima apertura):", state="disabled")
        self.v_theme = tk.StringVar(value=self.theme)
        m.add_radiobutton(label="      Scuro", variable=self.v_theme, value="scuro",
                          command=self.set_theme)
        m.add_radiobutton(label="      Windows 98", variable=self.v_theme, value="win98",
                          command=self.set_theme)
        m.add_separator()
        m.add_command(label="Nome dei file senza tag:", state="disabled")
        m.add_radiobutton(label="      Artista - Titolo", variable=self.v_order, value="at",
                          command=self.set_name_order)
        m.add_radiobutton(label="      Titolo - Artista", variable=self.v_order, value="ta",
                          command=self.set_name_order)
        m.add_separator()
        m.add_command(label="Doppioni tra le liste:", state="disabled")
        m.add_radiobutton(label="      Tieni (un brano in due liste compare due volte)",
                          variable=self.v_dups, value="tieni", command=self.set_dups)
        m.add_radiobutton(label="      Elimina (ogni brano una volta sola)",
                          variable=self.v_dups, value="elimina", command=self.set_dups)
        m.add_separator()
        item("⚙  Impostazioni Token", self.show_settings, busy_off=False)
        self._dg_item = m.index("end")
        item("🧹  Filtro file lista…", self.show_filter, busy_off=False)
        item("📚  Archivio brani sicuri…", self.show_archive, busy_off=False)
        item("➕  Aggiungi i verdi della lista all'archivio…", self.add_greens_to_archive)
        item("⬇  Controlla aggiornamenti", lambda: self.check_updates(manual=True), busy_off=False)
        item("📄  Apri il registro degli errori", self.open_log, busy_off=False)
        item("ⓘ  Info", self.show_about, busy_off=False)
        more["menu"] = m
        self.menu = m
        self._update_dg_label()
        self._show_src_why()

        self.v_folders = tk.StringVar()
        ttk.Label(r, textvariable=self.v_folders, style="Dim.TLabel", padding=(10, 0)).pack(fill="x")

        mid = ttk.Frame(r, padding=(8, 4, 8, 4))
        mid.pack(fill="both", expand=True)
        # la spunta è l'ultima colonna dei valori ma si vede per prima; durata, fonte e
        # copertina non si vedono nella lista ma nei dettagli del brano selezionato
        cols = ("n", "title", "authors", "artist", "dur", "source", "cover", "chk")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended",
                                 displaycolumns=("chk", "n", "title", "authors", "artist"))
        self._off = set()              # id dei brani senza spunta: non vanno nella lista salvata
        heads = [("chk", "✓", 34, "center"), ("n", "N.", 44, "e"), ("title", "Titolo", 260, "w"),
                 ("authors", "Autori (compositori e testo)", 270, "w"),
                 ("artist", "Artista", 190, "w"), ("dur", "Durata", 60, "e"),
                 ("source", "Fonte", 110, "w"), ("cover", "Cop.", 44, "center")]
        for c, t, w, a in heads:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a, stretch=c in ("title", "authors", "artist"))
        self.tree.heading("chk", command=self.toggle_all)
        for lev in ("verde", "giallo", "rosso"):
            self.tree.tag_configure(lev, foreground=C[{"verde": "green", "giallo": "yellow",
                                                      "rosso": "red"}[lev]])
        self.tree.tag_configure("errore", foreground=C["dim"])
        self.tree.tag_configure("corrente", background=C["current"])    # brano che si sta cercando
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.tree.bind("<space>", lambda e: self.toggle_selected())
        self.tree.bind("<Button-1>", self._on_click, add="+")
        # menu del tasto destro (sul Mac anche Ctrl+clic e il tasto 2)
        self.row_menu = tk.Menu(self.tree, tearoff=False, bg=C["panel"], fg=C["fg"],
                                activebackground=C["sel"], activeforeground="#ffffff",
                                disabledforeground=C["dim"], font=F)
        self.row_menu.add_command(label="↻  Ripeti scansione", command=self.research_selected)
        self.row_menu.add_command(label="✨  Chiedi a Gemini", command=self.ask_gemini)
        self.row_menu.add_command(label="✓  Rendi attendibile (verde)", command=self.mark_trusted)
        self.row_menu.add_separator()
        self.row_menu.add_command(label="☑  Spunta / togli la spunta", command=self.toggle_selected)
        self.row_menu.add_command(label="Togli dalla lista", command=self.remove_selected)
        self.row_menu.add_separator()
        self.row_menu.add_command(label="⇄  Inverti titolo e artista", command=self.swap_selected)
        self.row_menu.add_command(label="🖼  Aggiungi copertina…", command=self.covers_selected)
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>")
                                      if sys.platform == "darwin" else ()):
            self.tree.bind(seq, self._on_right_click)
        self.tree.bind("<Double-1>", lambda e: self.e_comp.focus_set())

        ed = ttk.Frame(r, style="Panel.TFrame", padding=(10, 8))
        ed.pack(fill="x", padx=8)
        self.v_title, self.v_comp, self.v_lyr, self.v_artist = (tk.StringVar() for _ in range(4))
        for i, (lab, var) in enumerate((("Titolo", self.v_title), ("Compositori", self.v_comp),
                                        ("Autori del testo", self.v_lyr), ("Artista", self.v_artist))):
            ttk.Label(ed, text=lab, style="Panel.TLabel").grid(row=i // 2, column=(i % 2) * 2,
                                                               sticky="w", padx=(0, 6), pady=2)
            e = ttk.Entry(ed, textvariable=var)
            e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="ew", padx=(0, 14), pady=2)
            e.bind("<Return>", lambda ev: self.apply_edit())
            if lab == "Compositori":
                self.e_comp = e
        ed.columnconfigure(1, weight=1)
        ed.columnconfigure(3, weight=1)
        bt = ttk.Frame(ed, style="Panel.TFrame")
        bt.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.btn_apply = ttk.Button(bt, text="Applica", command=self.apply_edit)
        self.btn_apply.pack(side="left")
        self.v_detail = tk.StringVar(value="Seleziona un brano per vederne i dettagli o correggerlo.")
        ttk.Label(bt, textvariable=self.v_detail, style="PDim.TLabel").pack(side="left", padx=(12, 0))

        # link ai siti, discreti: compaiono solo con un brano selezionato (servono quando
        # la ricerca automatica non trova niente)
        self.links = ttk.Frame(ed, style="Panel.TFrame")
        self.links.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(self.links, text="Non trovato? Controlla su:", style="PDim.TLabel").pack(side="left")
        for i, (text, cmd) in enumerate((("SIAE", self.check_siae), ("MusicBrainz", self.open_mb),
                                         ("Discogs", self.open_discogs),
                                         ("Genius", self.open_genius),
                                         ("✨ Chiedi a Gemini", self.ask_gemini))):
            if i:
                ttk.Label(self.links, text="·", style="PDim.TLabel").pack(side="left", padx=4)
            link = ttk.Label(self.links, text=text, style="Link.TLabel", cursor="hand2")
            link.pack(side="left", padx=(6 if i == 0 else 0, 0))
            link.bind("<Button-1>", lambda e, c=cmd: c())
        self.links.grid_remove()

        bot = ttk.Frame(r, padding=(8, 6, 8, 8))
        bot.pack(fill="x")
        self.v_status = tk.StringVar(value="Premi «1 Apri cartella» per iniziare.")
        # legenda dei semafori sulla stessa riga dello stato, a destra
        for text, col in (("● mancanti", "red"), ("● da controllare", "yellow"), ("● sicuri", "green")):
            ttk.Label(bot, text=text, foreground=C[col]).pack(side="right", padx=(8, 0))
        self.pb = ttk.Progressbar(bot, length=160, mode="determinate")
        self.pb.pack(side="right", padx=(8, 4))
        # contatore del tempo della ricerca
        self.v_timer = tk.StringVar(value="")
        self._timer = None                 # (inizio, quanti brani) durante una ricerca
        ttk.Label(bot, textvariable=self.v_timer, style="Dim.TLabel").pack(side="right", padx=(8, 0))
        # width=1: un messaggio lungo viene tagliato invece di spingere fuori la legenda
        ttk.Label(bot, textvariable=self.v_status, width=1).pack(side="left", fill="x", expand=True)

        r.bind_all("<Control-s>", lambda e: self.save_list())
        r.bind_all("<Command-s>", lambda e: self.save_list())
        self._update_folders()

    # ------------------------------------------------------------------ cartelle
    def _update_folders(self):
        n = len(self.folders)
        parts = []
        if n or not self.lists:
            parts.append("Cartelle: " + ("nessuna" if not n else "; ".join(self.folders[:3]) +
                                         (f" e altre {n - 3}" if n > 3 else "")))
        k = len(self.lists)
        if k == 1:
            parts.append("Lista: " + self.lists[0])
        elif k:
            names = ", ".join(os.path.basename(p) for p in self.lists[:3])
            parts.append(f"Liste: {k} file ({names}" + (f" e altri {k - 3})" if k > 3 else ")"))
        self.v_folders.set(" · ".join(parts))

    def _ask_folder(self):
        start = self.last_dir if self.last_dir and os.path.isdir(self.last_dir) else os.path.expanduser("~")
        d = filedialog.askdirectory(title="Scegli la cartella con i brani", initialdir=start)
        if d:
            self.last_dir = d
        return d

    def open_folder(self):
        """«Apri cartella»: la lista riparte da zero con i brani della cartella scelta."""
        if self.busy:
            return
        d = self._ask_folder()
        if not d:
            return
        self.clear()
        self.folders = [d]
        self._update_folders()
        self.load_folders([d])

    def _ask_lists(self):
        """La finestra per scegliere una o più liste (Ctrl/Cmd + clic). → elenco di percorsi."""
        start = self.last_csv_dir if self.last_csv_dir and os.path.isdir(self.last_csv_dir) \
            else (self.last_dir or os.path.expanduser("~"))
        paths = filedialog.askopenfilenames(
            title="Scegli una o più liste (CSV, playlist, cronologie del programma DJ)",
            initialdir=start,
            filetypes=[("Liste e cronologie", " ".join("*" + e for e in playlists.LIST_EXT)),
                       ("CSV", "*.csv *.txt"), ("Playlist e VirtualDJ", "*.m3u *.m3u8"),
                       ("Cronologia di Traktor", "*.nml"), ("Rekordbox (xml o txt)", "*.xml *.txt"),
                       ("Tutti i file", "*.*")])
        if isinstance(paths, str):                   # alcune versioni di Tk: una stringa
            paths = self.root.tk.splitlist(paths)
        return list(paths or [])

    def open_csv(self):
        """«o Lista»: la lista riparte da zero con i brani di uno o più file (CSV, playlist,
        cronologie del programma DJ), uniti in una sola lista."""
        if self.busy:
            return
        paths = self._ask_lists()
        if paths:
            self.load_csv(paths)

    def add_list(self):
        """Altro → «Aggiungi un'altra lista…»: i brani si aggiungono a quelli già in lista."""
        if self.busy:
            return
        paths = self._ask_lists()
        if paths:
            self.load_csv(paths, append=True)

    def load_csv(self, paths, append=False):
        """Legge una o più liste e le mette in una sola. Dentro un file i doppioni si uniscono;
        un brano che c'è in due liste diverse compare due volte (passaggi contati)."""
        if self.busy:
            return
        if isinstance(paths, str):
            paths = [paths]
        rows = []
        for path in paths:
            try:
                try:
                    rows += playlists.read_list(path)
                except playlists.ChoosePlaylist as c:     # Rekordbox: più playlist
                    names = self.choose_playlist(path, c.names)
                    if not names:
                        continue
                    for name in ([names] if isinstance(names, str) else names):
                        rows += playlists.read_rekordbox(path, name)
            except csvlist.CsvError as e:
                messagebox.showerror(APP_NAME, f"{os.path.basename(path)}\n\n{e}")
                continue
            self.lists.append(path)
        if self.v_dups.get() == "elimina":           # ogni brano una volta sola
            seen = {self._dup_key(r) for r in self.rows} if append else set()
            unique = []
            for r in rows:
                k = self._dup_key(r)
                if k not in seen:
                    seen.add(k)
                    unique.append(r)
            rows = unique
            if not rows:
                self.v_status.set("Nessun brano nuovo: erano già tutti in lista.")
                return
        if not rows:
            return
        self.last_csv_dir = os.path.dirname(paths[-1])
        opened = [p for p in paths if p in self.lists]
        if not append:
            self.clear()
            self.lists = opened
        self._update_folders()
        used = {id(r) for r in self.rows}            # brani già nella lista (letto qui, non nel thread)

        def job():
            self._post("progress", 0, len(rows))
            for i, row in enumerate(rows):
                if isinstance(row, str):             # il file del brano c'è: se ne leggono i tag
                    p = row
                    row = self.memory.get(p) or row_from_tags(read_tags(p))
                known = self.memory.get(row.path)       # già visto (anche in un'altra lista)
                if known is not None:
                    row = known
                else:
                    self.memory.put(row)
                if id(row) in used:                  # lo stesso brano di nuovo (doppione
                    row = dataclasses.replace(row)   # tenuto): una riga a sé
                used.add(id(row))
                if self.archive.apply(row):          # già confermato: subito verde
                    self.memory.put(row)
                self._post("add", row)
            self._post("progress", len(rows), len(rows))
            what = "dalla lista" if len(opened) == 1 else f"da {len(opened)} liste"
            return f"{len(rows)} brani {'aggiunti' if append else 'letti'} {what}"
        self._run(job, "Leggo la lista…")

    def choose_playlist(self, path, names):
        """Finestra per scegliere una o più playlist del file di Rekordbox (Ctrl/Cmd + clic).
        → elenco dei nomi (vuoto se si annulla)."""
        w = tk.Toplevel(self.root)
        w.title("Scegli la playlist")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        result = {"r": []}
        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Label(f, text=os.path.basename(path), font=(FAMILY, 12, "bold")).pack(anchor="w")
        ttk.Label(f, text="Nel file ci sono più playlist: scegli quella della serata (per più "
                  "playlist insieme: Ctrl o Cmd + clic).",
                  style="Dim.TLabel").pack(anchor="w", pady=(2, 8))
        lb = tk.Listbox(f, height=min(15, len(names)), width=60, bg=C["list_bg"], fg=C["fg"],
                        selectbackground=C["sel"], selectforeground="#ffffff",
                        highlightthickness=0, relief="flat", font=F, activestyle="none",
                        selectmode="extended")
        for n, count in names:
            lb.insert("end", f"{n}   ({count} brani)")
        lb.pack(fill="both", expand=True)
        hist = [i for i, (n, _) in enumerate(names) if "histor" in n.lower() or "cronolog" in n.lower()]
        lb.selection_set(hist[-1] if hist else 0)          # l'ultima cronologia, se c'è
        lb.see(lb.curselection()[0])

        def ok(*_):
            result["r"] = [names[i][0] for i in lb.curselection()]
            w.destroy()
        lb.bind("<Double-Button-1>", ok)
        w._ok = ttk.Button(bar, text="Apri", style="Accent.TButton", command=ok)
        w._ok.pack(side="right")
        ttk.Button(bar, text="Annulla", command=w.destroy).pack(side="right", padx=(0, 8))
        w._lb = lb
        self._playlist_win = w
        try:
            w.grab_set()
        except tk.TclError:
            pass
        w.wait_window()
        return result["r"]

    def add_folder(self):
        """Dal menu «Altro»: aggiunge i brani di un'altra cartella a quelli già in lista."""
        if self.busy:
            return
        d = self._ask_folder()
        if not d:
            return
        if d not in self.folders:
            self.folders.append(d)
        self._update_folders()
        self.load_folders([d])

    def clear(self):
        if self.busy:
            return
        self.rows = []
        self.folders = []
        self.lists = []
        self._off.clear()
        self.tree.delete(*self.tree.get_children())
        self._update_folders()
        self.v_status.set("Lista vuota.")

    def load_folders(self, folders):
        if self.busy:
            return
        sub = bool(self.v_sub.get())
        order = self.v_order.get()

        def job():
            files = scan([f for f in folders if os.path.exists(f)], recursive=sub)
            known = {Memory.key(r.path) for r in self.rows}
            files = [p for p in files if Memory.key(p) not in known]
            self._post("progress", 0, len(files))
            for i, p in enumerate(files):
                if self.cancel.is_set():
                    break
                row = self.memory.get(p)
                if row is not None and row.name_order == "?":   # ricordato da una versione
                    info = read_tags(p)                          # vecchia: si riguarda il nome
                    row.name_order = "at" if info.get("names_from_file") else ""
                    if row.name_order and (norm(row.title), norm(row.artist)) != \
                            (norm(info["title"]), norm(info["artist"])):
                        row.name_order = "mano"      # nomi cambiati a mano: non si toccano
                    self.memory.put(row)
                if row is None:
                    row = row_from_tags(read_tags(p))
                    self.memory.put(row)
                if row.name_order in ("at", "ta") and row.name_order != order:
                    self._swap_row(row)              # file «Titolo - Artista»
                    row.name_order = order
                    if not row.source:
                        row.note = ("titolo e artista dal nome del file («Titolo - Artista»)"
                                    if order == "ta" else "titolo/artista presi dal nome del file")
                    self.memory.put(row)
                if self.archive.apply(row):          # già confermato: subito verde
                    self.memory.put(row)
                self._post("add", row)
                if i % 10 == 0:
                    self._post("progress", i + 1, len(files))
            self._post("progress", len(files), len(files))
            return f"{len(files)} brani letti"
        self._run(job, "Leggo i brani…")

    # ------------------------------------------------------------------ ricerca
    def _make_discogs(self):
        tok = self.memory.settings.get("discogs_token", "")
        self.dg = discogs.Client(tok, os.path.join(data_dir(), "discogs_cache.json"),
                                 fetch=self.dg_fetch) if tok else None
        gtok = self.memory.settings.get("genius_token", "")
        self.gn = genius.Client(gtok, os.path.join(data_dir(), "genius_cache.json"),
                                fetch=self.genius_fetch) if gtok else None
        if hasattr(self, "v_dg"):
            self._update_dg_label()

    def _update_dg_label(self):
        self.v_dg.set("Discogs attivo" if self.dg else
                      "Discogs spento: aggiungi il token in ⚙ Impostazioni Token")
        if hasattr(self, "menu"):
            # stato di tutti i token: ✓ aggiunto, ✗ manca
            gem = bool(self.memory.settings.get("gemini_key"))
            self.menu.entryconfigure(
                self._dg_item, label="⚙  Impostazioni Token   (Discogs " +
                ("✓" if self.dg else "✗") + " · Genius " + ("✓" if self.gn else "✗") +
                " · Gemini " + ("✓" if gem else "✗") + ")")

    def _needs(self, row, force=False):
        if force:
            return True
        if row.source in ("a mano", "archivio"):
            return False
        if (row.composers or row.lyricists) and not self.v_all.get():
            return False
        ai = self.v_ai.get() and bool(self.memory.settings.get("gemini_key"))
        dg = self.dg is not None and self.v_src["dg"].get()
        gn = self.gn is not None and self.v_src["gn"].get()
        missing = not (row.composers or row.lyricists)
        return ((self.v_src["mb"].get() and not row.searched) or (dg and not row.searched_dg)
                or (gn and not row.searched_genius and missing)
                or (ai and not row.searched_ai and missing))

    def _gemini_client(self):
        key = self.memory.settings.get("gemini_key", "")
        if not key:
            return None
        if self._gemini is None or self._gemini.key != key:
            self._gemini = gemini.Client(key, fetch=self.gemini_fetch)
        return self._gemini

    def search(self, rows=None, force=False):
        if self.busy:
            return
        if self._gemini is not None:
            self._gemini.no_web = False      # a ogni ricerca si riprova anche la ricerca web
        if rows is None:
            # «Cerca autori»: solo i brani spuntati, a meno di «+ non spuntati»
            rows = self.rows if self.v_unchk.get() else self.checked_rows()
        todo = [r for r in rows if self._needs(r, force)]
        if not any(v.get() for v in self.v_src.values()):
            self.v_status.set("Tutte le fonti sono spente: accendine almeno una dal pulsante "
                              "«Fonti».")
            return
        if not todo:
            self.v_status.set("Niente da cercare: i brani spuntati hanno già gli autori o sono già "
                              "stati cercati." if self.rows else
                              "La lista è vuota: premi prima «1 Apri cartella».")
            return

        gem = self._gemini_client() if self.v_ai.get() else None
        on = {k: bool(v.get()) for k, v in self.v_src.items()}     # letto qui, non nel thread

        def job():
            found = 0
            err = {"dg": "", "mb": "", "ai": "", "gn": "", "skipped": 0}
            self.client.patience = 4

            def switch_off(k, e, why):
                """La fonte k si è bloccata: spenta per questa ricerca e nel menu «Fonti»."""
                on[k] = False
                err[k] = str(e)
                self._post("call", lambda: self._switch_off(k, why))
                self._post("warn", f"{e}\n\nHo spento {SOURCE_NAMES[k]} (motivo: {why}): la "
                           "ricerca continua con le altre fonti. Quando vuoi riaccendilo con la "
                           f"voce «{SOURCE_NAMES[k]}» del pulsante «Fonti», accanto a «Cerca autori». I "
                           "dettagli sono in Altro → Apri il registro degli errori.")

            def has(r):
                return r is not None and bool(r["composers"] or r["lyricists"])

            def try_discogs(row, t, a, label):
                """Discogs: risultato, o None se non c'è il token o se Discogs dà errore
                (lo si dice una volta e si continua senza)."""
                if self.dg is None or not on["dg"]:
                    return None
                self._post("status", f"Cerco su Discogs {label}: {t}…")
                try:
                    return discogs.lookup(self.dg, t, a, row.duration)
                except musicbrainz.NetworkError as e:
                    switch_off("dg", e, _short_reason(e))
                    return None

            def try_genius(row, t, a, label):
                if self.gn is None or not on["gn"]:
                    return None
                self._post("status", f"Cerco su Genius {label}: {t}…")
                try:
                    return genius.lookup(self.gn, t, a, row.duration)
                except musicbrainz.NetworkError as e:
                    switch_off("gn", e, _short_reason(e))
                    return None

            def try_mb(row, t, a, label, rec=""):
                """MusicBrainz: risultato, o None se è spento o si è appena bloccato (occupato,
                non risponde): allora si spegne e il brano resta da cercare su MusicBrainz."""
                if not on["mb"]:
                    return None
                self._post("status", f"Cerco su MusicBrainz {label}: {t}…")
                try:
                    return musicbrainz.lookup(self.client, t, a, row.duration, rec)
                except musicbrainz.NetworkError as e:
                    why = "occupato" if isinstance(e, musicbrainz.BusyError) else \
                        "non risponde" if "non raggiungibile" in str(e) else _short_reason(e)
                    switch_off("mb", e, why)
                    return None

            self._post("progress", 0, len(todo))
            for i, row in enumerate(todo):
                if self.cancel.is_set():
                    break
                self._post("current", row)
                label = f"{i + 1}/{len(todo)}"
                # dopo «Chiedi a Gemini» si cerca con i nomi dell'opera originale (remix, cover)
                q_title, q_artist = self._search_as.pop(id(row), (row.title, row.artist))
                res, src, notes, found_note = None, "", [], ""
                try:
                    # 1. Discogs
                    if force or not row.searched_dg:
                        dg = try_discogs(row, q_title, q_artist, label)
                        if dg is not None:
                            row.searched_dg = True
                            row.discogs_release = dg["discogs_release"] or row.discogs_release
                            if has(dg):
                                res, src, found_note = dg, "Discogs", dg["note"]
                                row.work_title = row.work_title or dg["work_title"]
                            notes.append(dg["note"])
                    # 2. MusicBrainz (se si blocca si spegne: il brano resta «da cercare» su
                    #    MusicBrainz e si prova con le altre fonti)
                    if not has(res) and (force or not row.searched):
                        mb = try_mb(row, q_title, q_artist, label, row.mb_recording)
                        if mb is None:
                            err["skipped"] += 1
                            notes.append("MusicBrainz spento: verrà cercato quando lo riaccendi")
                        else:
                            row.searched = True
                            row.mb_recording = mb["mb_recording"] or row.mb_recording
                            row.work_title, row.iswc = mb["work_title"] or row.work_title, mb["iswc"]
                            if has(mb):
                                res, src, found_note = mb, "MusicBrainz", mb["note"]
                            notes.append(mb["note"])
                    # 3. Genius
                    if not has(res) and (force or not row.searched_genius):
                        gn = try_genius(row, q_title, q_artist, label)
                        if gn is not None:
                            row.searched_genius = True
                            row.genius_url = gn["genius_url"] or row.genius_url
                            if has(gn):
                                res, src, found_note = gn, "Genius", gn["note"]
                            notes.append(gn["note"])
                    # 3b. titolo e artista dal nome del file: se non si trova, si prova al
                    #     contrario (file chiamati «Titolo - Artista»); se così si trova, si
                    #     scambiano nella lista. Giallo: è un'ipotesi da controllare
                    if not has(res) and row.name_order in ("at", "ta") and q_title and q_artist:
                        t, a = q_artist, q_title
                        got, where = try_discogs(row, t, a, label), "Discogs"
                        if not has(got):
                            got, where = try_mb(row, t, a, label), "MusicBrainz"
                        if not has(got):
                            got, where = try_genius(row, t, a, label), "Genius"
                        if has(got):
                            row.title, row.artist = row.artist, row.title
                            row.name_order = "mano"          # l'impostazione non lo rigira
                            res, src = dict(got, confidence=min(got["confidence"], 0.8)), where
                            found_note = ("titolo e artista erano invertiti nel nome del file: "
                                          "scambiati · " + (got["note"] or "autori da " + where))
                    # 4. Gemini: corregge titolo e artista (o trova l'opera originale) e si
                    #    ricerca con quei nomi; gli autori arrivano sempre da Discogs/MusicBrainz
                    if not has(res) and gem is not None and on["ai"] and \
                            (force or not row.searched_ai):
                        self._post("status", f"Chiedo a Gemini {label}: {row.title}…")
                        try:
                            corr = gem.correct(row.title, row.artist)
                        except gemini.GeminiError as e:
                            why = "chiave non accettata" if e.key_problem else \
                                "limite gratuito esaurito" if e.quota else _short_reason(e)
                            switch_off("ai", e, why)
                            corr = None
                        if corr is not None:
                            row.searched_ai = True
                            tries = []
                            if corr["original_title"] or corr["original_artist"]:
                                tries.append((corr["original_title"] or corr["title"],
                                              corr["original_artist"] or corr["artist"]))
                            tries.append((corr["title"], corr["artist"]))
                            done = {(norm(q_title), norm(q_artist))}
                            for t, a in tries:
                                if (norm(t), norm(a)) in done or not t:
                                    continue
                                done.add((norm(t), norm(a)))
                                got, where = try_discogs(row, t, a, label), "Discogs"
                                if not has(got):
                                    got, where = try_mb(row, t, a, label), "MusicBrainz"
                                if not has(got):
                                    got, where = try_genius(row, t, a, label), "Genius"
                                if has(got):
                                    # trovati con i nomi suggeriti dall'AI: sempre da controllare
                                    got = dict(got, confidence=min(got["confidence"], 0.8))
                                    res, src = got, where
                                    found_note = (f"cercato come «{t} — {a}» (nomi da Gemini) · "
                                                  f"{got['note'] or 'autori da ' + where}")
                                    break
                            else:
                                if len(done) > 1:
                                    notes.append(f"Gemini: «{tries[-1][0]} — {tries[-1][1]}», "
                                                 "non trovato neanche così")
                                else:
                                    notes.append("Gemini non ha corretto i nomi")
                except musicbrainz.NetworkError as e:
                    err["mb"] = str(e)
                    self._post("warn", err["mb"] + "\n\nLa ricerca si ferma qui. I dettagli sono "
                               "in Altro → Apri il registro degli errori.")
                    break
                if has(res):
                    row.note = found_note
                    if row.source != "tag" or force or self.v_all.get():
                        row.composers, row.lyricists = res["composers"], res["lyricists"]
                        row.source, row.confidence = src, res["confidence"]
                    found += 1
                elif notes:
                    row.note = " · ".join(n for n in notes if n)
                self.memory.put(row)
                self._post("update", row)
                self._post("progress", i + 1, len(todo))
            self.client.save()
            if self.dg:
                self.dg.save()
            if self.gn:
                self.gn.save()
            hint = ""
            if self.dg is None and any(not (r.composers or r.lyricists) for r in todo):
                hint = " · per cercare anche su Discogs aggiungi il token in ⚙ Impostazioni Token"
            if err["dg"]:
                hint += " · Discogs non ha funzionato (vedi il registro degli errori)"
            self.client.patience = 4
            if err["skipped"]:
                hint += (f" · MusicBrainz spento: {err['skipped']} brani da cercare lì quando lo "
                         "riaccendi")
            if err["gn"]:
                hint += " · Genius non ha funzionato"
            if err["ai"]:
                hint += " · Gemini non ha funzionato"
            return f"Ricerca finita: autori trovati per {found} brani su {len(todo)}" + hint
        self._timer = (time.monotonic(), len(todo))
        self.v_timer.set("⏱ 0:00")
        self._run(job, "Cerco gli autori…")

    def add_covers(self):
        """Copertine nei tag, solo per i brani che non ce l'hanno."""
        if self.busy:
            return
        todo = [r for r in self.rows if not r.has_cover and not r.error
                and r.path.lower().endswith(covers.SUPPORTED)]
        if not todo:
            self.v_status.set("Nessun brano WAV, AIFF o MP3 senza copertina." + self._summary())
            return
        if not messagebox.askyesno(
                "Copertine", f"Aggiungo la copertina ai {len(todo)} brani WAV, AIFF e MP3 che non "
                "ce l'hanno?\n\nGli altri formati e le copertine già presenti non vengono toccati. "
                "Nei file cambiano solo i tag, "
                "non il suono. Per trovarla il brano deve essere riconosciuto (MusicBrainz o "
                "Discogs): se serve, prima lo cerco. Se ne trovo più di una, ti faccio "
                "scegliere quale.\n\nPer sostituire una copertina che c'è già: tasto destro sul "
                "brano → «Aggiungi copertina…»."):
            return

        self._covers_job(todo, replace=False)

    def covers_selected(self):
        """Tasto destro → «Aggiungi copertina…» sui brani selezionati: si sceglie tra quelle
        trovate; se il brano ne ha già una la si vede e la si può sostituire."""
        if self.busy:
            return
        rows = [r for r in self._selected_rows() if not r.error]
        ok = [r for r in rows if r.path.lower().endswith(covers.SUPPORTED)]
        if not ok:
            self.v_status.set("Le copertine si scrivono solo nei file WAV, AIFF e MP3 (non nei "
                              "brani delle liste CSV).")
            return
        self._covers_job(ok, replace=True)

    def _ask_main(self, fn):
        """Dal thread della ricerca: fa fn() nel thread di Tk (una finestra) e ne aspetta la
        risposta. «Ferma» mentre si aspetta → "stop"."""
        box, ev = {}, threading.Event()

        def run():
            try:
                box["r"] = fn()
            finally:
                ev.set()
        self._post("call", run)
        while not ev.wait(0.2):
            if self.cancel.is_set():
                return "stop"
        return box.get("r")

    def _covers_job(self, todo, replace):
        """Cerca le copertine e le scrive. Se ne trova più di una (o il brano ne ha già una e
        replace è vero) si apre la finestra di scelta."""
        def job():
            added, missing, skipped = 0, [], 0
            self._post("progress", 0, len(todo))
            for i, row in enumerate(todo):
                if self.cancel.is_set():
                    break
                self._post("status", f"Copertina {i + 1}/{len(todo)}: {row.title}…")
                try:
                    if not row.mb_recording and not row.searched:
                        res = musicbrainz.lookup(self.client, row.title, row.artist, row.duration)
                        row.searched = True
                        row.mb_recording = res["mb_recording"]
                    if not row.mb_recording and self.dg and not row.discogs_release and not row.searched_dg:
                        dg = discogs.lookup(self.dg, row.title, row.artist, row.duration)
                        row.searched_dg = True
                        row.discogs_release = dg["discogs_release"]
                    found, why = covers.find_covers(row, self.client, self.dg)
                    current = covers.read_cover(row.path) if replace else None
                    choice = 0
                    if found and (len(found) > 1 or current):
                        choice = self._ask_main(lambda: self.choose_cover(
                            row, found, current, i, len(todo)))
                        if choice == "stop":
                            break
                    if not found:
                        missing.append(row.title)
                    elif choice is None:
                        skipped += 1
                    elif covers.write_cover(row.path, found[choice]["data"], replace=replace):
                        row.has_cover = True
                        added += 1
                        try:
                            st = os.stat(row.path)
                            row.mtime, row.size = st.st_mtime, st.st_size
                        except OSError:
                            pass
                    else:
                        row.has_cover = covers.has_cover(row.path)
                except musicbrainz.NetworkError as e:
                    self._post("status", str(e))
                    break
                except Exception as e:  # noqa: BLE001  un file non scrivibile non ferma gli altri
                    row.note = f"copertina non scritta ({type(e).__name__})"
                self.memory.put(row)
                self._post("update", row)
                self._post("progress", i + 1, len(todo))
            self.client.save()
            return f"Copertine aggiunte: {added} su {len(todo)}" + \
                (f" (non trovate: {len(missing)})" if missing else "") + \
                (f" (saltate: {skipped})" if skipped else "")
        self._run(job, "Cerco le copertine…")

    def _thumb(self, data, size=150):
        """(miniatura per Tk, «larghezza×altezza») di un'immagine; (None, "") se non si può."""
        try:
            import io
            from PIL import Image, ImageTk
            im = Image.open(io.BytesIO(data))
            dims = f"{im.width}×{im.height}"
            im = im.convert("RGB")
            im.thumbnail((size, size))
            return ImageTk.PhotoImage(im, master=self.root), dims
        except Exception:  # noqa: BLE001  senza Pillow: niente miniatura, solo il nome
            return None, ""

    def _cover_dialog(self, row, found, current, i, n):
        """La finestra «Scegli la copertina» (senza aspettare: la usa choose_cover)."""
        w = tk.Toplevel(self.root)
        w.title("Scegli la copertina")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        result = {"r": None}
        sel = tk.IntVar(value=0)

        def use(*_):
            result["r"] = sel.get()
            w.destroy()

        def stop():
            result["r"] = "stop"
            w.destroy()
        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        w._use = ttk.Button(bar, text="Sostituisci con questa" if current else "Usa questa",
                            style="Accent.TButton", command=use)
        w._use.pack(side="right")
        w._skip = ttk.Button(bar, text="Salta", command=w.destroy)
        w._skip.pack(side="right", padx=(0, 8))
        if n > 1:
            w._stop = ttk.Button(bar, text="Ferma", command=stop)
            w._stop.pack(side="left")
        head = f"{row.title} – {row.artist}" if row.artist else row.title
        ttk.Label(f, text=head, font=(FAMILY, 12, "bold")).pack(anchor="w")
        ttk.Label(f, text=(f"Brano {i + 1} di {n} · " if n > 1 else "") +
                  f"{len(found)} copertine trovate: clicca quella che vuoi" +
                  (" (a sinistra quella che ha ora)" if current else ""),
                  style="Dim.TLabel").pack(anchor="w", pady=(2, 10))
        grid = ttk.Frame(f)
        grid.pack(fill="both", expand=True)
        w._imgs = []
        cells = ([("cur", current)] if current else []) + list(enumerate(found))
        for pos, (k, item) in enumerate(cells):
            cur = k == "cur"
            img, dims = self._thumb(item if cur else item["data"])
            w._imgs.append(img)
            text = ("Attuale" if cur else item["source"]) + (f"\n{dims}" if dims else "")
            opts = dict(image=img, compound="top") if img else dict(width=18, height=6)
            if cur:
                cell = tk.Label(grid, text=text, bg=C["panel"], fg=C["dim"], font=F, padx=6,
                                pady=6, relief="flat", **opts)
            else:
                cell = tk.Radiobutton(grid, text=text, variable=sel, value=k, indicatoron=0,
                                      bg=C["panel"], fg=C["fg"], selectcolor=C["pick"],
                                      activebackground=C["sel"], font=F, padx=6, pady=6,
                                      relief="flat", offrelief="flat", bd=3, **opts)
                cell.bind("<Double-Button-1>", use)
            cell.grid(row=pos // 4, column=pos % 4, padx=4, pady=4, sticky="n")
        w.protocol("WM_DELETE_WINDOW", w.destroy)
        w._result = result
        return w

    def choose_cover(self, row, found, current=None, i=0, n=1):
        """Fa scegliere la copertina: indice in found, None («Salta») o "stop" («Ferma»)."""
        w = self._cover_dialog(row, found, current, i, n)
        try:
            w.grab_set()
        except tk.TclError:
            pass
        w.wait_window()
        return w._result["r"]

    def research_selected(self):
        rows = self._selected_rows()
        if rows:
            self.search(rows, force=True)
        else:
            messagebox.showinfo("Cerca di nuovo", "Seleziona prima uno o più brani nella lista.")

    def _search_or_stop(self):
        """Lo stesso pulsante cerca e, mentre l'app lavora, ferma."""
        if self.busy:
            self.stop()
        else:
            self.search()

    def stop(self):
        self.cancel.set()
        self.v_status.set("Mi fermo…")

    def _set_busy_ui(self, busy):
        self.btn_search.configure(text=self.STOP_TEXT if busy else self.SEARCH_TEXT)
        self._fit_toolbar()
        self.btn_save.state(["disabled" if busy else "!disabled"])
        for i in self._busy_items:
            self.menu.entryconfigure(i, state="disabled" if busy else "normal")

    # ------------------------------------------------------------------ lavoro in background
    def _run(self, job, msg):
        self.busy = True
        self.cancel.clear()
        self.v_status.set(msg)
        self._set_busy_ui(True)

        def worker():
            try:
                res = job()
            except Exception as e:  # noqa: BLE001
                res = f"Errore: {e}"
            self._post("done", res)
        threading.Thread(target=worker, daemon=True).start()

    def _post(self, *msg):
        self.ui_q.put(msg)

    def _tick(self):
        try:
            for _ in range(300):
                msg = self.ui_q.get_nowait()
                kind = msg[0]
                if kind == "add":
                    self.rows.append(msg[1])
                    self._insert(msg[1])
                elif kind == "update":
                    self._refresh_row(msg[1])
                elif kind == "current":
                    self._show_current(msg[1])
                elif kind == "gemini":
                    # la finestra di conferma si apre a lavoro finito (l'app non è più occupata)
                    self.root.after(150, lambda m=msg: self._gemini_dialog(m[1], m[2]))
                elif kind == "status":
                    self.v_status.set(msg[1])
                elif kind == "call":
                    msg[1]()
                elif kind == "warn":
                    self.root.after(100, lambda m=msg: messagebox.showwarning(APP_NAME, m[1]))
                elif kind == "progress":
                    self.pb.configure(maximum=max(1, msg[2]), value=msg[1])
                elif kind == "done":
                    self.busy = False
                    self._show_current(None)
                    self._set_busy_ui(False)
                    self.memory.save()
                    took = ""
                    if self._timer:
                        secs = time.monotonic() - self._timer[0]
                        per = secs / max(1, self._timer[1])
                        self.v_timer.set(f"⏱ {fmt_elapsed(secs)} · "
                                         f"{per:.1f} s a brano" if per < 10 else
                                         f"⏱ {fmt_elapsed(secs)} · {per:.0f} s a brano")
                        took = f" in {fmt_elapsed(secs)}"
                        self._timer = None
                    self.v_status.set(msg[1] + took + self._summary())
        except queue.Empty:
            pass
        if self._timer and self.busy:
            self.v_timer.set("⏱ " + fmt_elapsed(time.monotonic() - self._timer[0]))
        self.root.after(80, self._tick)

    def _summary(self):
        if not self.rows:
            return ""
        n = {"verde": 0, "giallo": 0, "rosso": 0}
        for r in self.rows:
            n[r.level] += 1
        return f" · {len(self.rows)} brani: {n['verde']} verdi, {n['giallo']} gialli, {n['rosso']} rossi"

    # ------------------------------------------------------------------ lista
    def _values(self, i, r):
        src = r.source + (f" {r.confidence:.0%}" if r.source in ("MusicBrainz", "Discogs") else "")
        return (i, r.title, r.authors or ("—" if r.searched else ""), r.artist,
                fmt_duration(r.duration), src, "✓" if r.has_cover else "",
                "☑" if self.is_checked(r) else "☐")

    def _insert(self, r):
        tag = "errore" if r.error and not r.title else r.level
        self.tree.insert("", "end", iid=str(id(r)), values=self._values(len(self.rows), r), tags=(tag,))

    def _show_current(self, r):
        """Durante la ricerca: evidenzia il brano che si sta cercando e porta la lista lì
        (senza cambiare la selezione, così il riquadro di correzione resta com'è)."""
        old = getattr(self, "_current", None)
        if old is not None and self.tree.exists(str(id(old))):
            self.tree.item(str(id(old)), tags=(old.level,))
        self._current = r
        if r is not None and self.tree.exists(str(id(r))):
            self.tree.item(str(id(r)), tags=(r.level, "corrente"))
            self.tree.see(str(id(r)))

    def _refresh_row(self, r):
        iid = str(id(r))
        if self.tree.exists(iid):
            i = next((n for n, x in enumerate(self.rows, 1) if x is r), 0)   # per identità
            tags = (r.level, "corrente") if r is getattr(self, "_current", None) else (r.level,)
            self.tree.item(iid, values=self._values(i, r), tags=tags)
        sel = self._selected_rows()
        if len(sel) == 1 and sel[0] is r:
            self._on_select()

    # ------------------------------------------------------------------ spunte
    def is_checked(self, r):
        return id(r) not in self._off

    def checked_rows(self):
        return [r for r in self.rows if self.is_checked(r)]

    def set_checked(self, rows, on):
        for r in rows:
            if on:
                self._off.discard(id(r))
            else:
                self._off.add(id(r))
            if self.tree.exists(str(id(r))):
                self.tree.set(str(id(r)), "chk", "☑" if on else "☐")

    def toggle_selected(self):
        """Spazio: se tra i selezionati ce n'è uno spuntato toglie la spunta a tutti, se no la mette."""
        sel = self._selected_rows()
        if sel:
            self.set_checked(sel, not any(self.is_checked(r) for r in sel))
        return "break"

    def toggle_all(self):
        """Clic sull'intestazione «✓»: spunta tutti, o li toglie tutti se erano già tutti spuntati."""
        self.set_checked(self.rows, len(self.checked_rows()) != len(self.rows))

    def mark_trusted(self):
        """«Rendi attendibile»: hai controllato gli autori, il brano diventa verde. Vale come una
        correzione a mano: le ricerche successive non lo toccano più."""
        sel = self._selected_rows()
        if not sel or self.busy:
            return
        ok = [r for r in sel if r.composers or r.lyricists]
        if not ok:
            messagebox.showinfo(APP_NAME, "Per renderlo verde servono gli autori: scrivili nel "
                                "riquadro sotto e premi «Applica» (diventa verde da solo).")
            return
        for r in ok:
            if r.source != "a mano":
                was = r.source or "?"
                r.note = f"confermato a mano (autori da {was})"
                r.source, r.confidence = "a mano", 1.0
            self.archive.put(r)                   # nell'archivio dei brani sicuri
            self.memory.put(r)
            self._refresh_row(r)
        self.memory.save()
        self._on_select()
        skipped = len(sel) - len(ok)
        self.v_status.set(f"{len(ok)} brani resi attendibili" +
                          (f" · {skipped} senza autori lasciati com'erano" if skipped else ""))

    def _swap_row(self, r):
        """Scambia titolo e artista. Gli autori trovati con i nomi sbagliati si tolgono (non
        quelli dei tag, a mano o dell'archivio). True se il brano va cercato di nuovo."""
        r.title, r.artist = r.artist, r.title
        if r.source in ("tag", "a mano", "archivio"):
            return False
        r.composers, r.lyricists, r.source, r.confidence = [], [], "", 0.0
        r.searched = r.searched_dg = r.searched_ai = r.searched_genius = False
        r.mb_recording = r.discogs_release = r.genius_url = ""
        r.work_title = r.iswc = ""
        r.note = "titolo e artista invertiti"
        return not self.archive.apply(r)            # già confermato con i nomi giusti: verde

    def _name_order_fix(self, r):
        """Mette nel verso scelto in Altro (Artista - Titolo o Titolo - Artista) i brani che
        hanno titolo e artista dal nome del file. True se li ha invertiti."""
        want = self.v_order.get()
        if r.name_order in ("at", "ta") and r.name_order != want:
            self._swap_row(r)
            r.name_order = want
            return True
        return False

    def set_theme(self):
        """Altro → Aspetto: si salva e si vede alla prossima apertura di Borderò."""
        name = self.v_theme.get()
        self.memory.settings["aspetto"] = name
        self.memory.save()
        if name != self.theme:
            messagebox.showinfo(APP_NAME, "Aspetto «" + ("Windows 98" if name == "win98" else
                                "Scuro") + "» salvato: chiudi e riapri Borderò per vederlo.")

    @staticmethod
    def _dup_key(item):
        """Chiave per riconoscere lo stesso brano: il file, o «csv:titolo|artista»."""
        return item if isinstance(item, str) else item.path

    def _remove_rows(self, rows):
        gone = {id(r) for r in rows}                 # per identità: due doppioni sono «uguali»
        for r in rows:
            self.tree.delete(str(id(r)))
            self._off.discard(id(r))
        self.rows = [r for r in self.rows if id(r) not in gone]
        for i, r in enumerate(self.rows, 1):
            self.tree.set(str(id(r)), "n", i)

    def set_dups(self):
        """Altro → «Doppioni tra le liste»: Tieni o Elimina. Con «Elimina» i doppioni già in
        lista si tolgono subito (resta il primo)."""
        self.memory.settings["doppioni"] = self.v_dups.get()
        self.memory.save()
        if self.busy:
            return
        if self.v_dups.get() == "elimina":
            seen, dups = set(), []
            for r in self.rows:
                k = self._dup_key(r)
                (dups.append(r) if k in seen else seen.add(k))
            self._remove_rows(dups)
            self._on_select()
            self.v_status.set(f"Doppioni eliminati: {len(dups)}" if dups else
                              "Doppioni: ogni brano una volta sola.")
        else:
            self.v_status.set("Doppioni tenuti: vale per le prossime liste che apri.")

    def set_name_order(self):
        """Cambiata l'impostazione «Nome dei file senza tag»: vale anche per la lista aperta."""
        self.memory.settings["nome_file"] = self.v_order.get()
        n = 0
        for r in self.rows:
            if self._name_order_fix(r):
                self.memory.put(r)
                self._refresh_row(r)
                n += 1
        self.memory.save()
        self._on_select()
        verso = "Titolo - Artista" if self.v_order.get() == "ta" else "Artista - Titolo"
        self.v_status.set(f"Nomi dei file senza tag letti come «{verso}»" +
                          (f": invertiti {n} brani, premi «Cerca autori»" if n else ""))

    def swap_selected(self):
        """«Inverti titolo e artista»: per i file chiamati «Titolo - Artista». Gli autori trovati
        con i nomi sbagliati si tolgono e il brano viene cercato di nuovo; quelli dei tag, scritti
        a mano o dell'archivio restano."""
        sel = self._selected_rows()
        if not sel or self.busy:
            return
        again = []
        for r in sel:
            if self._swap_row(r):
                again.append(r)
            if r.name_order in ("at", "ta"):
                r.name_order = "mano"               # deciso a mano: l'impostazione non lo tocca
            self.memory.put(r)
            self._refresh_row(r)
        self.memory.save()
        self._on_select()
        self.v_status.set(f"Titolo e artista invertiti per {len(sel)} brani")
        if again:
            self.search(again, force=True)

    def _on_right_click(self, e):
        """Tasto destro su un brano: lo seleziona (se non lo era già) e apre il menu."""
        iid = self.tree.identify_row(e.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        busy = "disabled" if self.busy else "normal"
        one = len(self.tree.selection()) == 1
        self.row_menu.entryconfigure(0, state=busy)
        self.row_menu.entryconfigure(1, state=busy if one else "disabled")
        self.row_menu.entryconfigure(2, state=busy)
        self.row_menu.entryconfigure(5, state=busy)
        self.row_menu.entryconfigure(7, state=busy)
        self.row_menu.entryconfigure(8, state=busy)
        try:
            self.row_menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.row_menu.grab_release()
        return "break"

    def _on_click(self, e):
        if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) == "#1":
            iid = self.tree.identify_row(e.y)
            r = next((x for x in self.rows if str(id(x)) == iid), None)
            if r is not None:
                self.set_checked([r], not self.is_checked(r))
                return "break"          # il clic sulla casella non cambia la selezione

    def _selected_rows(self):
        ids = set(self.tree.selection())
        return [r for r in self.rows if str(id(r)) in ids]

    def remove_selected(self):
        """Toglie i brani dalla lista (i file restano dove sono)."""
        if self.busy:
            return
        self._remove_rows(self._selected_rows())

    def _on_select(self):
        sel = self._selected_rows()
        if len(sel) != 1:
            self.links.grid_remove()
            for v in (self.v_title, self.v_comp, self.v_lyr, self.v_artist):
                v.set("")
            self.v_detail.set(f"{len(sel)} brani selezionati" if sel else "")
            return
        self.links.grid()
        r = sel[0]
        self.v_title.set(r.title)
        self.v_comp.set(join_names(r.composers))
        self.v_lyr.set(join_names(r.lyricists))
        self.v_artist.set(r.artist)
        bits = [r.file_name or "dal CSV"]
        if r.duration:
            bits.append(fmt_duration(r.duration))
        if r.source:
            bits.append("fonte: " + r.source +
                        (f" {r.confidence:.0%}" if r.source in ("MusicBrainz", "Discogs") else ""))
        bits.append("copertina sì" if r.has_cover else "senza copertina")
        if r.album:
            bits.append(r.album)
        if r.work_title and r.work_title.lower() != r.title.lower():
            bits.append(f"opera: {r.work_title}")
        if r.iswc:
            bits.append(f"ISWC {r.iswc}")
        if r.note:
            bits.append(r.note)
        if r.error:
            bits.append(r.error)
        self.v_detail.set(" · ".join(bits))

    def apply_edit(self):
        sel = self._selected_rows()
        if len(sel) != 1:
            return
        r = sel[0]
        old = (r.title, r.artist)
        r.title = self.v_title.get().strip()
        r.artist = self.v_artist.get().strip()
        comp, lyr = split_names(self.v_comp.get()), split_names(self.v_lyr.get())
        if comp != r.composers or lyr != r.lyricists:
            r.composers, r.lyricists = comp, lyr
            r.source, r.confidence = ("a mano", 1.0) if (comp or lyr) else ("", 0.0)
        # archivio dei brani sicuri: i brani confermati a mano (riconosciuti anche col titolo
        # di prima); autori cancellati → via dall'archivio
        if r.source == "a mano":
            self.archive.put(r, extra=[old] if old != (r.title, r.artist) else ())
        elif not (comp or lyr):
            self.archive.remove_row(*old)
            self.archive.remove_row(r.title, r.artist)
        self.memory.put(r)
        self.memory.save()
        self._refresh_row(r)
        self.v_status.set("Correzione salvata (i file audio non vengono modificati)." + self._summary())

    def open_mb(self):
        sel = self._selected_rows()
        if len(sel) != 1:
            messagebox.showinfo("Controlla su MusicBrainz", "Seleziona prima un brano nella lista.")
            return
        if len(sel) == 1 and sel[0].mb_recording:
            webbrowser.open(MB_URL + sel[0].mb_recording)
        elif len(sel) == 1:
            q = f"{sel[0].title} {sel[0].artist}".strip()
            webbrowser.open("https://musicbrainz.org/search?type=recording&query=" +
                            urllib.parse.quote(q))

    def open_discogs(self):
        """Pagina Discogs del brano: la release trovata, oppure la ricerca titolo + artista."""
        from .text import clean_title, main_artist
        sel = self._selected_rows()
        if len(sel) != 1:
            messagebox.showinfo("Controlla su Discogs", "Seleziona prima un brano nella lista.")
            return
        r = sel[0]
        if r.discogs_release:
            webbrowser.open("https://www.discogs.com/release/" + r.discogs_release)
        else:
            q = f"{main_artist(r.artist)} {clean_title(r.title)}".strip()
            webbrowser.open("https://www.discogs.com/search/?type=all&q=" + urllib.parse.quote(q))

    def open_genius(self):
        """Pagina Genius del brano: quella trovata, oppure la ricerca titolo + artista."""
        sel = self._selected_rows()
        if len(sel) != 1:
            messagebox.showinfo("Controlla su Genius", "Seleziona prima un brano nella lista.")
            return
        r = sel[0]
        webbrowser.open(r.genius_url or genius.search_url(r.title, r.artist))

    def check_siae(self):
        """Il repertorio SIAE non si può leggere in automatico: si apre l'Archivio Opere e si
        copia il titolo pulito (senza «Radio Edit», «feat.»…) da incollare nella ricerca."""
        from .text import clean_title
        sel = self._selected_rows()
        if len(sel) != 1:
            messagebox.showinfo("Controlla su SIAE", "Seleziona prima un brano nella lista: copio il "
                                "titolo e apro l'Archivio Opere della SIAE, dove incollarlo.")
            return
        r = sel[0]
        t = clean_title(r.work_title or r.title)
        self.root.clipboard_clear()
        self.root.clipboard_append(t)
        self.v_status.set(f"Titolo «{t}» copiato. Nell'Archivio Opere SIAE incollalo nel campo Titolo "
                          "(Ctrl+V), poi riporta qui gli autori che trovi e premi Applica.")
        webbrowser.open(SIAE_URL)

    # ------------------------------------------------------------------ salvataggio
    def save_list(self):
        if self.busy:
            return
        if not self.rows:
            messagebox.showinfo(APP_NAME, "La lista è vuota: premi prima «1 Apri cartella».")
            return
        rows = self.checked_rows()
        if not rows:
            messagebox.showinfo(APP_NAME, "Nessun brano spuntato: spunta i brani da mettere "
                                "nella lista (clic sulla casella, o Spazio).")
            return
        path = filedialog.asksaveasfilename(
            title="Salva la lista dei brani", defaultextension=".xlsx",
            initialfile="Borderò brani.xlsx",
            filetypes=[(n, "*" + e) for n, e in export.FORMATS])
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".xlsx"
        out_rows, filtered = self._filtered(rows)
        try:
            export.save(out_rows, path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Lista non salvata:\n{e}")
            return
        red = sum(1 for r in rows if r.level == "rosso")
        out = len(self.rows) - len(rows)
        self.v_status.set(f"Lista salvata: {path} · {len(rows)} brani su {len(self.rows)}" +
                          (f" · {filtered} titoli puliti dal filtro" if filtered else "") +
                          (f" ({out} esclusi)" if out else "") +
                          (f" · {red} senza autori, da completare" if red else ""))

    # ------------------------------------------------------------------ Gemini (a richiesta)
    def ask_gemini(self):
        """«Chiedi a Gemini»: corregge titolo e artista del brano selezionato (cercando su
        internet) e propone l'opera originale; poi, se confermi, si rifà la ricerca."""
        sel = self._selected_rows()
        if len(sel) != 1 or self.busy:
            return
        key = self.memory.settings.get("gemini_key", "")
        if not key:
            if messagebox.askyesno(APP_NAME, "Per usare Gemini serve una chiave gratuita di Google "
                                   "AI Studio.\n\nAprire le impostazioni per aggiungerla?"):
                self.show_settings()
            return
        self._gemini_client()
        row = sel[0]

        def job():
            try:
                res = self._gemini.correct(row.title, row.artist)
            except gemini.GeminiError as e:
                self._post("warn", str(e))
                return str(e).split("\n")[0]
            self._post("gemini", row, res)
            return "Gemini ha risposto: controlla la proposta."
        self._run(job, f"Chiedo a Gemini (cerca anche su internet): {row.title}…")

    def _gemini_dialog(self, row, res):
        w = tk.Toplevel(self.root)
        w.title("Proposta di Gemini")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Gemini propone questi nomi per cercare il brano", font=F_BOLD).grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text=res.get("note") or "", style="Dim.TLabel", wraplength=520,
                  justify="left").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))
        v = {k: tk.StringVar(value=res.get(k, "")) for k in
             ("title", "artist", "original_title", "original_artist")}
        fields = (("Titolo", "title"), ("Artista", "artist"),
                  ("Opera originale (per remix e cover)", None),
                  ("Titolo originale", "original_title"), ("Artista originale", "original_artist"))
        r = 2
        for label, k in fields:
            if k is None:
                ttk.Label(f, text=label, style="Dim.TLabel").grid(row=r, column=0, columnspan=2,
                                                                  sticky="w", pady=(10, 2))
            else:
                ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=2)
                ttk.Entry(f, textvariable=v[k], width=48).grid(row=r, column=1, sticky="we", pady=2)
            r += 1
        ttk.Label(f, text=f"Prima: {row.title} — {row.artist}", style="Dim.TLabel").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(8, 0))
        r += 1
        if res.get("sources"):
            ttk.Label(f, text="Pagine consultate su internet:", style="Dim.TLabel").grid(
                row=r, column=0, columnspan=2, sticky="w", pady=(8, 0))
            r += 1
            for title, url in res["sources"]:
                link = tk.Label(f, text=title[:70], fg=C["link"], bg=C["bg"], cursor="hand2",
                                font=(FAMILY, 9, "underline"))
                link.grid(row=r, column=0, columnspan=2, sticky="w")
                link.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
                r += 1
        ttk.Label(f, text="Gemini corregge solo i nomi: gli autori arrivano poi da MusicBrainz o "
                          "Discogs. Puoi modificare i campi prima di confermare.",
                  style="Dim.TLabel", wraplength=520, justify="left").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        r += 1
        bt = ttk.Frame(f)
        bt.grid(row=r, column=0, columnspan=2, sticky="e", pady=(12, 0))

        def apply():
            t, a = v["title"].get().strip(), v["artist"].get().strip()
            ot, oa = v["original_title"].get().strip(), v["original_artist"].get().strip()
            if t:
                row.title = t
            if a:
                row.artist = a
            self.memory.put(row)
            self._refresh_row(row)
            self._on_select()
            if ot or oa:
                self._search_as[id(row)] = (ot or row.title, oa or row.artist)
            w.destroy()
            self.search([row], force=True)
        ttk.Button(bt, text="Annulla", command=w.destroy).pack(side="right")
        ttk.Button(bt, text="Applica e cerca", style="Accent.TButton", command=apply).pack(
            side="right", padx=(0, 6))
        f.columnconfigure(1, weight=1)
        self._gemini_win, self._gemini_vars, self._gemini_apply = w, v, apply
        return w

    # ------------------------------------------------------------------ archivio dei brani sicuri
    def _greens_to_add(self):
        return [r for r in self.rows if r.level == "verde" and (r.composers or r.lyricists)
                and r.source != "archivio"]

    def add_greens_to_archive(self, parent=None):
        """Tutti i brani verdi della lista nell'archivio, dopo una conferma: premere il pulsante
        vale come averli controllati."""
        rows = self._greens_to_add()
        if not rows:
            messagebox.showinfo("Archivio brani sicuri", "Nella lista non ci sono brani verdi da "
                                "aggiungere. Apri una cartella o un CSV, controlla gli autori e "
                                "rendi verdi i brani giusti (tasto destro → Rendi attendibile).",
                                parent=parent or self.root)
            return 0
        if not messagebox.askyesno("Archivio brani sicuri", f"Aggiungere all'archivio {len(rows)} "
                                   "brani verdi?\n\nEntrano come confermati da te: la volta dopo "
                                   "saranno subito verdi e non verranno più cercati. Se qualcuno "
                                   "non ti convince, controllalo prima.", parent=parent or self.root):
            return 0
        for r in rows:
            self.archive.put(r, save=False)
        self.archive.save()
        self.v_status.set(f"{len(rows)} brani verdi aggiunti all'archivio dei brani sicuri "
                          f"({len(self.archive.entries())} in tutto).")
        return len(rows)

    def show_archive(self):
        """Gestione dell'archivio: cerca, togli le voci sbagliate, esporta e importa."""
        w = tk.Toplevel(self.root)
        w.title("Archivio brani sicuri")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=12)
        f.pack(fill="both", expand=True)
        # i pulsanti si impacchettano per primi, in fondo: restano interi anche se la finestra
        # è piccola o lo schermo di Windows ingrandisce il testo (125%, 150%)
        bt = ttk.Frame(f)
        bt.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(f, text="Brani confermati a mano: quando ricompaiono, da qualunque cartella o CSV, "
                          "sono subito verdi e non vengono cercati di nuovo.",
                  style="Dim.TLabel", wraplength=780, justify="left").pack(anchor="w")
        top = ttk.Frame(f)
        top.pack(fill="x", pady=(8, 6))
        ttk.Label(top, text="Cerca:").pack(side="left")
        v_q = tk.StringVar()
        ttk.Entry(top, textvariable=v_q, width=36).pack(side="left", padx=(6, 0))
        v_n = tk.StringVar()
        ttk.Label(top, textvariable=v_n, style="Dim.TLabel").pack(side="right")
        cols = ("title", "artist", "comp", "lyr", "saved")
        tv = ttk.Treeview(f, columns=cols, show="headings", selectmode="extended", height=12)
        for c, t, wd in (("title", "Titolo", 200), ("artist", "Artista", 150),
                         ("comp", "Compositori", 200), ("lyr", "Autori del testo", 160),
                         ("saved", "Confermato il", 120)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=c != "saved")
        tv.pack(fill="both", expand=True)
        keys_of = {}

        def fill(*_):
            tv.delete(*tv.get_children())
            keys_of.clear()
            q = v_q.get().strip().lower()
            shown = 0
            for keys, e in self.archive.entries():
                vals = (e.get("title", ""), e.get("artist", ""), join_names(e.get("composers", [])),
                        join_names(e.get("lyricists", [])), archive._date_it(e.get("saved", "")))
                if q and q not in " ".join(vals).lower():
                    continue
                iid = tv.insert("", "end", values=vals)
                keys_of[iid] = keys
                shown += 1
            total = len(self.archive.entries())
            v_n.set(f"{total} brani" + (f" · {shown} mostrati" if q else ""))
        v_q.trace_add("write", fill)

        def remove():
            sel = tv.selection()
            if not sel:
                return
            if not messagebox.askyesno("Archivio brani sicuri", f"Togliere {len(sel)} brani "
                                       "dall'archivio?\n\nNella lista e nei file non cambia niente; "
                                       "la prossima volta verranno cercati di nuovo.", parent=w):
                return
            for iid in sel:
                self.archive.remove_keys(keys_of.get(iid, []))
            fill()

        def do_export():
            path = filedialog.asksaveasfilename(parent=w, title="Esporta l'archivio",
                                                defaultextension=".json",
                                                initialfile="Borderò archivio.json",
                                                filetypes=[("Archivio Borderò", "*.json")])
            if path:
                self.archive.export(path)
                messagebox.showinfo("Archivio brani sicuri", f"Archivio esportato:\n{path}\n\n"
                                    "Sull'altro computer: Archivio brani sicuri → Importa.", parent=w)

        def do_import():
            path = filedialog.askopenfilename(parent=w, title="Importa un archivio",
                                              filetypes=[("Archivio Borderò", "*.json"),
                                                         ("Tutti i file", "*.*")])
            if not path:
                return
            try:
                n = self.archive.import_(path)
            except (OSError, ValueError) as e:
                messagebox.showerror("Archivio brani sicuri", f"Non riesco a leggerlo:\n{e}", parent=w)
                return
            fill()
            messagebox.showinfo("Archivio brani sicuri", f"{n} voci importate.", parent=w)
        n_green = len(self._greens_to_add())

        def add_greens():
            if self.add_greens_to_archive(parent=w):
                fill()
                b_add.configure(text="➕ Aggiungi i verdi della lista (0)", state="disabled")
        b_add = ttk.Button(bt, text=f"➕ Aggiungi i verdi della lista ({n_green})",
                           style="Accent.TButton", command=add_greens)
        b_add.pack(side="left", padx=(0, 12))
        if not n_green:
            b_add.state(["disabled"])
        ttk.Button(bt, text="Togli dall'archivio", command=remove).pack(side="left")
        ttk.Button(bt, text="Esporta…", command=do_export).pack(side="left", padx=(12, 0))
        ttk.Button(bt, text="Importa…", command=do_import).pack(side="left", padx=(6, 0))
        ttk.Button(bt, text="Chiudi", command=w.destroy).pack(side="right")
        tv.bind("<Delete>", lambda e: remove())
        fill()
        w.update_idletasks()
        w.minsize(min(w.winfo_reqwidth(), 900), w.winfo_reqheight())
        self._archive_ui = (w, v_q, tv, v_n, remove, do_export, do_import)
        self._archive_add = add_greens
        return w

    # ------------------------------------------------------------------ filtro della lista salvata
    def _filter_settings(self):
        st = self.memory.settings
        return (st.get("filtro_attivo", True), st.get("filtro_versioni", True),
                st.get("filtro_parole", list(DEFAULT_FILTER_WORDS)))

    def _filtered(self, rows):
        """Copie dei brani con i titoli puliti dal «Filtro file lista» (i brani nella lista
        dell'app non cambiano). Restituisce anche quanti titoli sono cambiati."""
        on, versions, words = self._filter_settings()
        if not on:
            return rows, 0
        out, n = [], 0
        for r in rows:
            t = filter_title(r.title, words, versions)
            n += t != r.title
            out.append(dataclasses.replace(r, title=t) if t != r.title else r)
        return out, n

    def show_filter(self):
        """«Filtro file lista»: parole da togliere dai titoli quando si salva la lista."""
        on, versions, words = self._filter_settings()
        w = tk.Toplevel(self.root)
        w.title("Filtro file lista")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Filtro dei titoli nella lista salvata", font=F_BOLD).pack(anchor="w")
        ttk.Label(f, text="Quando salvi la lista, toglie dai titoli le parole che con la canzone "
                          "non c'entrano.\nNella lista dell'app i titoli restano come sono.",
                  style="Dim.TLabel", justify="left").pack(anchor="w", pady=(2, 10))
        v_on = tk.BooleanVar(value=on)
        v_ver = tk.BooleanVar(value=versions)
        ttk.Checkbutton(f, text="Pulisci i titoli quando salvi la lista", variable=v_on).pack(anchor="w")
        ttk.Checkbutton(f, text="Togli anche versioni e note da DJ: (Extended Mix), (Radio Edit), "
                               "grid & break…, feat. …, (128kbit)", variable=v_ver).pack(anchor="w")
        ttk.Label(f, text="Parole da togliere (una per riga; mai la prima parola del titolo):").pack(
            anchor="w", pady=(10, 2))
        txt = tk.Text(f, height=8, width=50, bg=C["list_bg"], fg=C["fg"], insertbackground=C["fg"],
                      relief="flat", font=F)
        txt.insert("1.0", "\n".join(words))
        txt.pack(fill="x")
        ttk.Label(f, text="Prova un titolo:").pack(anchor="w", pady=(10, 2))
        v_try = tk.StringVar(value=next((r.title for r in self.rows if
                                         filter_title(r.title, words, versions) != r.title),
                                        "Living on my own grid&edit"))
        ttk.Entry(f, textvariable=v_try, width=52).pack(fill="x")
        res = ttk.Label(f, text="", style="Dim.TLabel")
        res.pack(anchor="w", pady=(4, 0))

        def cur_words():
            return [x.strip() for x in txt.get("1.0", "end").splitlines() if x.strip()]

        def preview(*_):
            t = v_try.get()
            res.configure(text="→ " + (filter_title(t, cur_words(), v_ver.get()) if v_on.get() else t))
        for ev in ("<KeyRelease>",):
            txt.bind(ev, preview)
        v_try.trace_add("write", preview)
        v_on.trace_add("write", preview)
        v_ver.trace_add("write", preview)
        preview()
        bt = ttk.Frame(f)
        bt.pack(fill="x", pady=(12, 0))

        def defaults():
            txt.delete("1.0", "end")
            txt.insert("1.0", "\n".join(DEFAULT_FILTER_WORDS))
            preview()

        def save():
            self.memory.settings.update(filtro_attivo=bool(v_on.get()),
                                        filtro_versioni=bool(v_ver.get()),
                                        filtro_parole=cur_words())
            self.memory.save()
            w.destroy()
        ttk.Button(bt, text="Parole di base", command=defaults).pack(side="left")
        ttk.Button(bt, text="Annulla", command=w.destroy).pack(side="right")
        ttk.Button(bt, text="Salva", style="Accent.TButton", command=save).pack(side="right", padx=(0, 6))
        self._filter_ui = (v_on, v_ver, txt, v_try, res, save)
        return w

    def show_settings(self):
        """Token di Discogs (facoltativo): senza, si usa solo MusicBrainz."""
        w = tk.Toplevel(self.root)
        w.title("Impostazioni Token")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Token di Discogs (facoltativo)", font=F_BOLD).pack(anchor="w")
        ttk.Label(f, text="Serve per cercare gli autori su Discogs quando MusicBrainz non li ha, e "
                          "per le copertine da Discogs. È gratuito.\n\n"
                          "1. Premi «Apri la pagina dei token» ed entra con il tuo account Discogs\n"
                          "    (se non ce l'hai, crealo: è gratis).\n"
                          "2. Nella pagina «Developers» premi «Generate new token».\n"
                          "3. Copia il codice che compare e incollalo qui sotto (Ctrl+V).\n"
                          "4. Premi «Salva». Poi «Cerca autori» userà anche Discogs.",
                  style="Dim.TLabel", justify="left").pack(anchor="w", pady=(2, 8))
        tok = tk.StringVar(value=self.memory.settings.get("discogs_token", ""))
        e = ttk.Entry(f, textvariable=tok, width=52)
        e.pack(fill="x")
        drow = ttk.Frame(f)
        drow.pack(fill="x", pady=(6, 0))
        ttk.Button(drow, text="Apri la pagina dei token", command=lambda: webbrowser.open(
            discogs.TOKEN_PAGE)).pack(side="left")
        dres = ttk.Label(f, text="", style="Dim.TLabel", wraplength=480, justify="left")

        def test_dg():
            client = discogs.Client(tok.get(), fetch=self.dg_fetch, interval=0)

            def fn():
                if not client.token:
                    raise RuntimeError("Scrivi prima il token.")
                me = client.get("oauth/identity") or {}
                return f"✓ Token valido (utente Discogs: {me.get('username', '?')})."

            def done(msg, ok):
                dres.configure(text=msg if ok else "✗ " + msg)
            self._test_in_background(dres, fn, done)
        ttk.Button(drow, text="Prova Discogs", command=test_dg).pack(side="left", padx=(6, 0))
        dres.pack(anchor="w", pady=(4, 0))

        ttk.Label(f, text="Token di Genius (facoltativo)", font=F_BOLD).pack(anchor="w", pady=(16, 0))
        ttk.Label(f, text="Genius ha gli autori di molti brani (anche dance e remix famosi). È gratuito:\n"
                          "1. Premi «Apri la pagina di Genius» ed entra (o crea un account).\n"
                          "2. «New API Client»: nome e sito qualsiasi (per esempio Borderò e "
                          "https://example.com), poi «Save».\n"
                          "3. Premi «Generate Access Token», copia il «Client Access Token» e "
                          "incollalo qui sotto (Ctrl+V).",
                  style="Dim.TLabel", justify="left").pack(anchor="w", pady=(2, 8))
        gntok = tk.StringVar(value=self.memory.settings.get("genius_token", ""))
        ttk.Entry(f, textvariable=gntok, width=52, show="•").pack(fill="x")
        gnrow = ttk.Frame(f)
        gnrow.pack(fill="x", pady=(6, 0))
        ttk.Button(gnrow, text="Apri la pagina di Genius", command=lambda: webbrowser.open(
            genius.TOKEN_PAGE)).pack(side="left")
        gnres = ttk.Label(f, text="", style="Dim.TLabel", wraplength=480, justify="left")

        def test_gn():
            client = genius.Client(gntok.get(), fetch=self.genius_fetch, interval=0)

            def fn():
                if not client.token:
                    raise RuntimeError("Scrivi prima il token.")
                client.get("search", q="Volare Domenico Modugno")
                return "✓ Token valido."

            def done(msg, ok):
                gnres.configure(text=msg if ok else "✗ " + msg)
            self._test_in_background(gnres, fn, done)
        ttk.Button(gnrow, text="Prova Genius", command=test_gn).pack(side="left", padx=(6, 0))
        gnres.pack(anchor="w", pady=(4, 0))

        ttk.Label(f, text="Chiave di Gemini (facoltativa)", font=F_BOLD).pack(anchor="w", pady=(16, 0))
        ttk.Label(f, text="«Cerca autori» la usa per i brani che Discogs e MusicBrainz non trovano, e "
                          "c'è «Chiedi a Gemini»\nnel riquadro del brano: corregge titolo e "
                          "artista scritti male e trova l'opera originale\ndi remix e cover, "
                          "cercando su internet. È gratuita entro i limiti di Google.\n\n"
                          "1. Premi «Apri Google AI Studio» ed entra con il tuo account Google.\n"
                          "2. Premi «Create API key» (o «Crea chiave API»).\n"
                          "3. Copia la chiave e incollala qui sotto (Ctrl+V), poi premi «Salva».",
                  style="Dim.TLabel", justify="left").pack(anchor="w", pady=(2, 8))
        gkey = tk.StringVar(value=self.memory.settings.get("gemini_key", ""))
        ttk.Entry(f, textvariable=gkey, width=52, show="•").pack(fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Apri Google AI Studio", command=lambda: webbrowser.open(
            gemini.KEY_PAGE)).pack(side="left")
        gres = ttk.Label(f, text="", style="Dim.TLabel", wraplength=480, justify="left")

        def test_gem():
            def fn():
                if not gkey.get().strip():
                    raise RuntimeError("Scrivi prima la chiave.")
                model = gemini.Client(gkey.get(), fetch=self.gemini_fetch).check()
                return f"✓ Chiave valida (modello: {model})."

            def done(msg, ok):
                gres.configure(text=msg if ok else "✗ " + msg)
            self._test_in_background(gres, fn, done)
        ttk.Button(row, text="Prova Gemini", command=test_gem).pack(side="left", padx=(6, 0))

        def save():
            s = self.memory.settings
            for k, key, v in (("dg", "discogs_token", tok), ("gn", "genius_token", gntok),
                              ("ai", "gemini_key", gkey)):
                if v.get().strip() and v.get().strip() != s.get(key, ""):
                    self.v_src[k].set(True)          # token nuovo: la fonte si riaccende
            self.memory.settings["discogs_token"] = tok.get().strip()
            self.memory.settings["gemini_key"] = gkey.get().strip()
            self.memory.settings["genius_token"] = gntok.get().strip()
            self.memory.save()
            self._make_discogs()
            self.v_status.set("Discogs attivo: «Cerca autori» lo userà per i brani ancora senza "
                              "autori." if self.dg else "Discogs non attivo (nessun token).")
            w.destroy()
        ttk.Button(row, text="Salva", style="Accent.TButton", command=save).pack(side="right")
        ttk.Button(row, text="Annulla", command=w.destroy).pack(side="right", padx=(0, 6))
        gres.pack(anchor="w", pady=(4, 0))
        self._settings_win = w
        self._settings_save = save
        self._settings_token = tok
        self._settings_test = (test_dg, dres, test_gem, gres)
        self._settings_genius = (gntok, test_gn, gnres)
        self._settings_gemini = gkey
        return w

    # ------------------------------------------------------------------ aggiornamenti
    def check_updates(self, manual=False):
        """In sottofondo: c'è una versione più nuova su GitHub? All'avvio non disturba se non
        c'è niente (o se la versione è stata saltata); dal menu dice sempre com'è andata."""
        def work():
            try:
                info = updater.check(fetch=self.update_fetch)
            except updater.UpdateError as e:
                if manual:
                    self._post("warn", str(e))
                return
            self._post("call", lambda: self._update_offer(info, manual))
        threading.Thread(target=work, daemon=True).start()

    def _update_offer(self, info, manual):
        if info is None:
            if manual:
                messagebox.showinfo(APP_NAME, f"Hai già l'ultima versione ({__version__}).")
            return None
        if not manual and self.memory.settings.get("salta_versione") == info["version"]:
            return None
        w = tk.Toplevel(self.root)
        w.title("Aggiornamento disponibile")
        w.configure(bg=C["bg"])
        w.transient(self.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"È disponibile {APP_NAME} {info['version']}  (hai la {__version__})",
                  font=F_BOLD).pack(anchor="w")
        notes = info["notes"].replace("**", "").replace("## ", "").strip()
        if len(notes) > 900:
            notes = notes[:900].rsplit("\n", 1)[0] + "\n…"
        ttk.Label(f, text=notes, style="Dim.TLabel", wraplength=560, justify="left").pack(
            anchor="w", pady=(8, 10))
        how = ("Si scarica l'installer e si avvia; Borderò si chiude per lasciarlo lavorare."
               if sys.platform.startswith("win") else
               "Si scarica lo zip nella cartella Download e si apre: trascina la nuova "
               "Bordero.app in Applicazioni, sostituendo quella vecchia."
               if sys.platform == "darwin" else "Si apre la pagina della versione nuova.")
        ttk.Label(f, text=how, style="Dim.TLabel", wraplength=560, justify="left").pack(anchor="w")
        bt = ttk.Frame(f)
        bt.pack(fill="x", pady=(12, 0))

        def skip():
            self.memory.settings["salta_versione"] = info["version"]
            self.memory.save()
            w.destroy()

        def go():
            w.destroy()
            self.install_update(info)
        ttk.Button(bt, text="Salta questa versione", command=skip).pack(side="left")
        ttk.Button(bt, text="Più tardi", command=w.destroy).pack(side="right")
        ttk.Button(bt, text="Aggiorna", style="Accent.TButton", command=go).pack(
            side="right", padx=(0, 6))
        self._update_win = w
        return w

    def install_update(self, info):
        if not info.get("url"):
            webbrowser.open(info["page"])
            return
        if self.busy:
            messagebox.showinfo(APP_NAME, "Aspetta che finisca la ricerca, poi riprova.")
            return

        def job():
            def prog(done, total):
                if total:
                    self._post("progress", done, total)
            try:
                path = updater.download(info["url"], info["name"], prog,
                                        opener=self.update_opener, version=info["version"])
            except updater.UpdateError as e:
                self._post("warn", str(e) + "\n\nPuoi scaricarla a mano dalla pagina delle "
                           "versioni (si apre ora).")
                self._post("call", lambda: webbrowser.open(info["page"]))
                return "Aggiornamento non riuscito."
            self._post("call", lambda: self._after_download(path))
            return "Aggiornamento scaricato."
        self._run(job, f"Scarico {APP_NAME} {info['version']}…")

    def _after_download(self, path):
        try:
            updater.launch(path)
        except OSError as e:
            messagebox.showwarning(APP_NAME, f"Il file è stato scaricato qui:\n{path}\n\n"
                                   f"Non riesco ad aprirlo ({e}): aprilo tu.")
            return
        if sys.platform.startswith("win"):
            self.quit()                    # l'installer deve poter sostituire i file

    def open_log(self):
        from .store import log_path
        p = log_path()
        if not os.path.exists(p):
            messagebox.showinfo(APP_NAME, "Nessun errore registrato finora.")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(p)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])
        except OSError:
            messagebox.showinfo(APP_NAME, f"Il registro è qui:\n{p}")

    def _test_in_background(self, label, fn, done):
        """Prova di Discogs o Gemini senza bloccare la finestra."""
        label.configure(text="Provo…")

        def work():
            try:
                msg, ok = fn(), True
            except Exception as e:  # noqa: BLE001
                msg, ok = str(e), False
            self._post("call", lambda: done(msg, ok))     # Tk solo dal thread principale
        threading.Thread(target=work, daemon=True).start()

    def show_about(self):
        messagebox.showinfo(
            f"Info su {APP_NAME}",
            f"{APP_NAME} {__version__}\n\nLegge i brani delle cartelle scelte e prepara l'elenco "
            "con titoli e autori per il programma musicale (borderò).\n\nAutori: dai tag dei file, "
            "da MusicBrainz (dati aperti, musicbrainz.org) e, con il token, da Discogs.\n"
            "«Chiedi a Gemini» (Google, con la tua chiave) corregge solo titoli e artisti.\n"
            "Dati e immagini di Discogs: discogs.com. I file audio non vengono modificati.\n"
            "Controlla sempre gli autori sul repertorio SIAE prima della consegna.\n\n"
            "Realizzato da AudioLab")

    def quit(self):
        self.cancel.set()
        self.memory.settings.update(ultima_cartella=self.last_dir, ultima_cartella_csv=self.last_csv_dir,
                                    sottocartelle=bool(self.v_sub.get()),
                                    cerca_tutti=bool(self.v_all.get()),
                                    cerca_non_spuntati=bool(self.v_unchk.get()),
                                    gemini_auto=bool(self.v_ai.get()))
        self._save_sources()
        self.memory.settings.pop("cartelle", None)
        self.memory.save()
        self.client.save()
        self.root.destroy()


def fmt_elapsed(secs):
    """65 → «1:05»; 3725 → «1:02:05»."""
    secs = int(round(secs))
    h, rest = divmod(secs, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def main():
    from .certs import use_bundled_certs
    use_bundled_certs()
    root = tk.Tk()
    App(root)
    root.mainloop()
