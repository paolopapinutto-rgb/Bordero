"""Righe della lista, cartella dei dati dell'app e memoria tra un avvio e l'altro."""
import json
import os
import sys
from dataclasses import asdict, dataclass, field

from .text import join_names


def data_dir():
    """Dove l'app tiene impostazioni e memoria (mai accanto ai brani)."""
    env = os.environ.get("BORDERO_DATA_DIR")
    if env:
        return env
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Bordero")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Bordero")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        "bordero")


SOURCES = ("tag", "Discogs", "MusicBrainz", "Genius", "CSV", "a mano", "archivio", "")


def log_path():
    return os.path.join(data_dir(), "registro.txt")


def log(msg):
    """Registro degli errori (registro.txt nella cartella dei dati): serve per capire cosa
    rispondono Discogs, MusicBrainz e Gemini quando qualcosa non va."""
    import datetime
    try:
        p = log_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p) and os.path.getsize(p) > 300_000:     # tiene solo la parte recente
            with open(p, encoding="utf-8", errors="replace") as f:
                old = f.read()[-150_000:]
            with open(p, "w", encoding="utf-8") as f:
                f.write(old)
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except OSError:
        pass


@dataclass
class Row:
    path: str
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: float = 0.0
    composers: list = field(default_factory=list)
    lyricists: list = field(default_factory=list)
    source: str = ""             # da dove vengono gli autori: tag, MusicBrainz, a mano
    confidence: float = 0.0      # 0–1, quanto è sicura la corrispondenza
    mb_recording: str = ""
    work_title: str = ""
    iswc: str = ""
    note: str = ""
    has_cover: bool = False
    error: str = ""
    searched: bool = False       # già cercato su MusicBrainz
    searched_dg: bool = False    # già cercato su Discogs
    searched_ai: bool = False    # già chiesto a Gemini (nella ricerca automatica)
    searched_genius: bool = False  # già cercato su Genius
    genius_url: str = ""
    discogs_release: str = ""
    mtime: float = 0.0
    size: int = 0
    # titolo e artista presi dal nome «X - Y» del file: in che verso sono letti ora
    # ("at" = Artista - Titolo, "ta" = Titolo - Artista, "mano" = invertiti a mano, "" = no)
    name_order: str = "?"

    @property
    def authors(self):
        """Compositori e autori del testo insieme, senza doppioni."""
        return join_names(list(self.composers) + list(self.lyricists))

    @property
    def level(self):
        """Semaforo: verde (sicuro), giallo (da controllare), rosso (mancano gli autori)."""
        if not self.composers and not self.lyricists:
            return "rosso"
        if self.source in ("tag", "a mano", "CSV", "archivio") or self.confidence >= 0.85:
            return "verde"
        return "giallo"

    @property
    def from_csv(self):
        """Brano letto da una lista CSV: non c'è un file audio."""
        return self.path.startswith("csv:")

    @property
    def file_name(self):
        return "" if self.from_csv else os.path.basename(self.path)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        names = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in names})


def row_from_tags(info):
    r = Row(path=info["path"], title=info.get("title", ""), artist=info.get("artist", ""),
            album=info.get("album", ""), duration=info.get("duration", 0.0),
            composers=list(info.get("composers", [])), lyricists=list(info.get("lyricists", [])),
            mb_recording=info.get("mb_recording", ""), has_cover=info.get("has_cover", False),
            error=info.get("error", ""))
    if r.composers or r.lyricists:
        r.source, r.confidence = "tag", 1.0
    if info.get("from_filename"):
        r.note = "titolo/artista presi dal nome del file"
    r.name_order = "at" if info.get("names_from_file") else ""
    try:
        st = os.stat(r.path)
        r.mtime, r.size = st.st_mtime, st.st_size
    except OSError:
        pass
    return r


class Memory:
    """Righe già lette e cercate (correzioni a mano comprese) e impostazioni."""

    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "memoria.json")
        self.rows = {}
        self.settings = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.rows = d.get("brani", {})
            self.settings = d.get("impostazioni", {})
        except (OSError, ValueError):
            pass

    @staticmethod
    def key(path):
        if path.startswith("csv:"):          # brani da CSV: la chiave è già titolo|artista
            return path
        return os.path.normcase(os.path.abspath(path))

    def get(self, path):
        """Riga ricordata, solo se il file non è cambiato da allora."""
        d = self.rows.get(self.key(path))
        if not d:
            return None
        if path.startswith("csv:"):
            return Row.from_dict(d)
        try:
            st = os.stat(path)
        except OSError:
            return None
        if abs(d.get("mtime", 0) - st.st_mtime) > 1e-3 or d.get("size") != st.st_size:
            return None
        return Row.from_dict(d)

    def put(self, row):
        self.rows[self.key(row.path)] = row.to_dict()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"brani": self.rows, "impostazioni": self.settings}, f,
                          ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass
