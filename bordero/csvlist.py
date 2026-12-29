"""Lettura di liste di brani da file CSV (o .txt con tabulazioni), per esempio la cronologia
di una serata esportata dal programma DJ, o una lista salvata da Borderò stesso.

Ogni riga diventa una Row senza file audio: il suo «path» è una chiave «csv:titolo|artista»,
così la memoria riconosce lo stesso brano anche in un altro CSV."""
import csv
import io
import re

from .store import Row
from .text import looks_like_version, norm, split_names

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
    "year": ("year", "anno"),
}
# colonne con numeri (durata, BPM, anno): servono da punto fermo per riallineare le righe
NUMERIC = ("length", "durata", "duration", "time", "bpm", "year", "anno")
_NUM = re.compile(r"^\d+(?:[.,:]\d+)*$")
# un pezzo che è solo una nota da DJ: torna nel titolo
_DJ_NOTE = re.compile(r"^(grid|re-?edit|edit|rework|custom|bootleg|mash-?up|extended|cut|short)\b", re.I)


class CsvError(Exception):
    pass


def csv_key(title, artist):
    return CSV_PREFIX + " ".join(title.lower().split()) + "|" + " ".join(artist.lower().split())


def is_csv_row(row):
    return row.path.startswith(CSV_PREFIX)


def _decode(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):       # UTF-16 (per esempio Rekordbox, .txt)
        return raw.decode("utf-16")
    if len(raw) > 3 and raw[1:4:2] == b"\x00\x00" and raw[0] and raw[2]:   # UTF-16 senza BOM
        try:
            return raw.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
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


def _is_num(v):
    return bool(_NUM.match(v.strip()))


def _anchor(header, after):
    """Prima colonna con numeri dopo titolo e artista, e se la segue un'altra colonna con numeri."""
    names = [" ".join(h.strip().lower().split()) for h in header]
    for i in range(after + 1, len(names)):
        if names[i] in NUMERIC:
            return i, i + 1 < len(names) and names[i + 1] in NUMERIC
    return None, False


def _width(line):
    """Numero di colonne senza quelle vuote in fondo."""
    n = len(line)
    while n and not line[n - 1].strip():
        n -= 1
    return n


def _split_pieces(pieces, has_album):
    """Riga scorsa: i pezzi prima delle colonne con i numeri → titolo, artista, album."""
    pieces = [" ".join(p.split()) for p in pieces]
    title, rest = pieces[0], pieces[1:]
    album = rest.pop() if has_album and rest else ""
    artists = []
    for p in rest:
        if not p:
            continue
        if _DJ_NOTE.match(p) or looks_like_version(p):
            title += " " + p
        elif norm(p) in norm(title) or norm(p) == norm(album) or \
                any(norm(p) == norm(a) for a in artists):
            continue
        else:
            artists.append(p)
    return title, ", ".join(artists), album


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

    ti = cols["title"]
    width = _width(lines[0])
    anchor, pair = _anchor(lines[0], max(ti, cols.get("artist", ti)))
    has_album = anchor is not None and ti < cols.get("album", -1) < anchor

    rows, seen = [], set()
    for line in lines[1:]:
        # alcuni programmi (per esempio Engine DJ) non mettono tra virgolette i campi con «;»:
        # la riga ha colonne in più e scorre. Si ritrova il posto giusto dalle colonne con i
        # numeri (durata, BPM).
        shift = 0
        if anchor is not None:
            for j in range(ti + 1, len(line)):
                if _is_num(line[j]) and (not pair or (j + 1 < len(line) and _is_num(line[j + 1]))):
                    shift = max(0, j - anchor)
                    break

        def cell(what, line=line, shift=shift):
            i = cols.get(what)
            if i is None:
                return ""
            if anchor is not None and i > anchor:
                i += shift
            return " ".join(line[i].split()) if i < len(line) else ""

        if shift:
            title, artist, album = _split_pieces(line[ti:anchor + shift], has_album)
        else:
            title, artist, album = cell("title"), cell("artist"), cell("album")
        if not title or (not artist and len(title) < 2):     # righe vuote o spazzatura
            continue
        # compositori e autori dal CSV solo se la riga è sicuramente al suo posto: l'anno, se
        # c'è, deve essere un numero; altrimenti la riga non deve avere colonne in più
        not_longer = not shift and _width(line) <= width
        year = cell("year")
        trusted = (_is_num(year) or (not year and not_longer)) if "year" in cols else not_longer
        key = csv_key(title, artist)
        if key in seen:                      # lo stesso brano due volte: una riga sola
            continue
        seen.add(key)
        r = Row(path=key, title=title, artist=artist, album=album,
                iswc=cell("iswc") if trusted else "",
                composers=split_names(cell("composers")) if trusted else [],
                lyricists=split_names(cell("lyricists")) if trusted else [])
        if r.composers or r.lyricists:
            r.source, r.confidence = "CSV", 1.0
        rows.append(r)
    return rows
