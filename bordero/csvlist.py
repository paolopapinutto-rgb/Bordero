"""Lettura di liste di brani da file CSV (o .txt con tabulazioni), per esempio la cronologia
di una serata esportata dal programma DJ, o una lista salvata da Borderò stesso.

Ogni riga diventa una Row senza file audio: il suo «path» è una chiave «csv:titolo|artista»,
così la memoria riconosce lo stesso brano anche in un altro CSV."""
import csv
import io

from .store import Row
from .text import split_names

CSV_PREFIX = "csv:"

# nomi di colonna riconosciuti (minuscolo, senza spazi ai lati)
COLS = {
    "title": ("title", "titolo", "track", "track title", "tracktitle", "name", "nome", "brano",
              "song", "titolo brano", "titolo opera"),
    "artist": ("artist", "artista", "artists", "artisti", "artista / interprete", "interprete",
               "esecutore", "performer"),
    "composers": ("composer", "composers", "compositore", "compositori", "musica", "music by"),
    "lyricists": ("lyricist", "lyricists", "autore del testo", "autori del testo", "autore testo",
                  "paroliere", "testo", "lyrics by"),
    "album": ("album",),
    "iswc": ("iswc",),
}


class CsvError(Exception):
    pass


def csv_key(title, artist):
    return CSV_PREFIX + " ".join(title.lower().split()) + "|" + " ".join(artist.lower().split())


def is_csv_row(row):
    return row.path.startswith(CSV_PREFIX)


def _decode(raw):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def _delimiter(text):
    first = next((l for l in text.splitlines() if l.strip()), "")
    counts = {d: first.count(d) for d in (";", "\t", ",", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ";"


def _columns(header):
    found = {}
    for i, h in enumerate(header):
        name = " ".join(h.strip().lower().split())
        for what, names in COLS.items():
            if name in names and what not in found:
                found[what] = i
    return found


def read_csv(path):
    """Righe del CSV come lista di Row. Solleva CsvError se manca la colonna del titolo."""
    try:
        with open(path, "rb") as f:
            text = _decode(f.read())
    except OSError as e:
        raise CsvError(f"Non riesco ad aprire il file: {e}")
    lines = list(csv.reader(io.StringIO(text), delimiter=_delimiter(text)))
    lines = [l for l in lines if any(c.strip() for c in l)]
    if not lines:
        raise CsvError("Il file è vuoto.")
    cols = _columns(lines[0])
    if "title" not in cols:
        found = ", ".join(c.strip() for c in lines[0] if c.strip()) or "nessuna"
        raise CsvError("Non trovo la colonna del titolo (Title o Titolo).\n"
                       f"Colonne trovate: {found}")

    def cell(line, what):
        i = cols.get(what)
        return " ".join(line[i].split()) if i is not None and i < len(line) else ""

    rows, seen = [], set()
    for line in lines[1:]:
        title, artist = cell(line, "title"), cell(line, "artist")
        if not title:
            continue
        key = csv_key(title, artist)
        if key in seen:                      # lo stesso brano due volte: una riga sola
            continue
        seen.add(key)
        r = Row(path=key, title=title, artist=artist, album=cell(line, "album"),
                iswc=cell(line, "iswc"), composers=split_names(cell(line, "composers")),
                lyricists=split_names(cell(line, "lyricists")))
        if r.composers or r.lyricists:
            r.source, r.confidence = "CSV", 1.0
        rows.append(r)
    return rows
