"""Liste di brani da aprire con «o Lista»: CSV (vedi csvlist), playlist .m3u/.m3u8 (anche la
cronologia di VirtualDJ, che è un .m3u), la cronologia di Traktor (.nml) e la collezione
esportata da Rekordbox (.xml, si sceglie la playlist). Il .txt di Rekordbox lo legge csvlist.

read_list(path) restituisce una lista di elementi, nell'ordine della serata:
- una Row senza file audio (chiave «csv:titolo|artista», come per i CSV), quando il file del
  brano non c'è su questo computer;
- il percorso (str) del file audio, quando c'è: Borderò ne legge i tag come per le cartelle
  (così funzionano anche copertine e tag)."""
import html
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET

from . import csvlist
from .csvlist import CsvError, csv_key
from .store import Row
from .tags import AUDIO_EXT
from .text import from_filename

LIST_EXT = (".csv", ".txt", ".m3u", ".m3u8", ".nml", ".xml")


class ChoosePlaylist(CsvError):
    """Il file ha più playlist: names è l'elenco [(nome, brani)] tra cui scegliere."""

    def __init__(self, names):
        super().__init__("Scegli la playlist")
        self.names = names
_VDJ = re.compile(r"<(\w+)>(.*?)</\1>", re.S)


def read_list(path):
    """Gli elementi della lista (vedi sopra). Solleva CsvError se non si legge."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".m3u", ".m3u8"):
        return read_m3u(path)
    if ext == ".nml":
        return read_nml(path)
    if ext == ".xml":
        return read_rekordbox(path)
    return csvlist.read_csv(path)


def _text(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise CsvError(f"Non riesco ad aprire il file: {e}")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return csvlist._decode(raw)


def _local(entry, base):
    """Il percorso del file indicato da una riga della playlist (assoluto o relativo alla
    cartella della playlist, anche come «file://...»)."""
    if entry.lower().startswith("file:"):
        u = urllib.parse.urlparse(entry)
        p = urllib.parse.unquote(u.path)
        if re.match(r"^[A-Za-z]:$", u.netloc):      # file://C:/... (scritto male, ma capita)
            p = u.netloc + p
        elif re.match(r"^/[A-Za-z]:/", p):         # file:///C:/... su Windows
            p = p[1:]
        entry = p
    if not os.path.isabs(entry) and not re.match(r"^[A-Za-z]:[\\/]", entry):
        entry = os.path.join(base, entry)
    return os.path.normpath(entry)


def _row(title, artist, seen, out, duration=0.0):
    title, artist = " ".join(title.split()), " ".join(artist.split())
    if not title:
        return
    key = csv_key(title, artist)
    if key in seen:                                 # lo stesso brano due volte: una riga sola
        return
    seen.add(key)
    out.append(Row(path=key, title=title, artist=artist, duration=duration))


def read_m3u(path):
    """Playlist .m3u/.m3u8 (anche la cronologia di VirtualDJ con le righe #EXTVDJ)."""
    text = _text(path)
    base = os.path.dirname(os.path.abspath(path))
    out, seen = [], set()
    info = {}
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.upper().startswith("#EXTINF:"):
            head, _, name = line[8:].partition(",")
            try:
                info["duration"] = max(0.0, float(head.split()[0]))
            except (ValueError, IndexError):
                pass
            if " - " in name:
                info.setdefault("artist", name.split(" - ", 1)[0])
                info.setdefault("title", name.split(" - ", 1)[1])
            elif name.strip():
                info.setdefault("title", name)
            continue
        if line.upper().startswith("#EXTVDJ:"):        # VirtualDJ: <artist>…</artist><title>…
            tags = {k.lower(): html.unescape(v) for k, v in _VDJ.findall(line[8:])}
            if tags.get("title"):
                info["title"] = tags["title"] + (f" ({tags['remix']})" if tags.get("remix") else "")
                info["artist"] = tags.get("artist", "")
            try:
                info["duration"] = float(tags.get("songlength", "") or info.get("duration", 0))
            except ValueError:
                pass
            continue
        if line.startswith("#"):
            continue
        local = _local(line, base)
        if os.path.splitext(local)[1].lower() in AUDIO_EXT and os.path.isfile(local):
            if local not in seen:
                seen.add(local)
                out.append(local)
        else:
            title, artist = info.get("title", ""), info.get("artist", "")
            if not title:                           # niente informazioni: dal nome del file
                name = re.split(r"[\\/]", line)[-1]
                artist, title = from_filename(name)
            _row(title, artist, seen, out, info.get("duration", 0.0))
        info = {}
    if not out:
        raise CsvError("Nella playlist non ho trovato brani.")
    return out


def _traktor_path(volume, dir_, file_):
    """Il file di una voce di Traktor su questo computer, se c'è (VOLUME «C:» su Windows,
    il nome del disco su Mac: «Macintosh HD» è la radice, gli altri sono in /Volumes)."""
    rel = (dir_ or "").replace("/:", "/").strip("/")
    cands = []
    if re.match(r"^[A-Za-z]:$", volume or ""):
        cands.append(os.path.join(volume + os.sep, *rel.split("/"), file_))
    else:
        cands.append(os.path.join("/", rel, file_))
        if volume:
            cands.append(os.path.join("/Volumes", volume, rel, file_))
    for c in cands:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return None


def read_nml(path):
    """Cronologia di Traktor (Documenti/Native Instruments/Traktor …/History/*.nml): i brani
    nell'ordine della serata; quelli solo ascoltati in cuffia (non suonati) restano fuori."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError) as e:
        raise CsvError(f"Non riesco a leggere il file di Traktor: {e}")
    root = tree.getroot()
    if root.tag != "NML":
        raise CsvError("Non sembra un file di Traktor (.nml).")
    tracks = {}
    collection = []
    for e in root.iterfind("COLLECTION/ENTRY"):
        loc = e.find("LOCATION")
        vol, dir_, file_ = ((loc.get("VOLUME", ""), loc.get("DIR", ""), loc.get("FILE", ""))
                            if loc is not None else ("", "", ""))
        info = e.find("INFO")
        try:
            dur = float(info.get("PLAYTIME_FLOAT") or info.get("PLAYTIME") or 0) if info is not None else 0.0
        except ValueError:
            dur = 0.0
        ext = e.find("EXTENDEDDATA")
        t = {"title": e.get("TITLE", ""), "artist": e.get("ARTIST", ""), "duration": dur,
             "file": _traktor_path(vol, dir_, file_), "name": file_,
             "public": ext is None or ext.get("PLAYEDPUBLIC", "1") != "0"}
        tracks[vol + dir_ + file_] = t
        collection.append(t)
    order = []
    for pk in root.iterfind(".//PLAYLIST/ENTRY/PRIMARYKEY"):
        t = tracks.get(pk.get("KEY", ""))
        if t is not None:
            order.append(t)
    out, seen = [], set()
    for t in order or collection:
        if not t["public"]:
            continue
        if t["file"]:
            if t["file"] not in seen:
                seen.add(t["file"])
                out.append(t["file"])
            continue
        title, artist = t["title"], t["artist"]
        if not title and t["name"]:
            artist, title = from_filename(t["name"])
        _row(title, artist, seen, out, t["duration"])
    if not out:
        raise CsvError("Nel file di Traktor non ho trovato brani suonati.")
    return out


def _rekordbox(path):
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as e:
        raise CsvError(f"Non riesco a leggere il file di Rekordbox: {e}")
    if root.tag != "DJ_PLAYLISTS":
        raise CsvError("Non sembra un file di Rekordbox (File → Esporta la collezione in "
                       "formato xml).")
    lists = []

    def walk(node, prefix):
        for n in node.findall("NODE"):
            name = n.get("Name", "")
            if n.get("Type") == "1":                          # playlist
                keys = [t.get("Key", "") for t in n.findall("TRACK")]
                if keys:
                    lists.append((prefix + name, keys))
            else:                                             # cartella
                walk(n, prefix + (name + " / " if name and name != "ROOT" else ""))
    pl = root.find("PLAYLISTS")
    if pl is not None:
        walk(pl, "")
    return root, lists


def rekordbox_playlists(path):
    """[(nome, numero di brani)] delle playlist nel file .xml di Rekordbox."""
    return [(n, len(k)) for n, k in _rekordbox(path)[1]]


def read_rekordbox(path, playlist=None):
    """I brani di una playlist (o della cronologia) del file .xml di Rekordbox. Se ce n'è più
    di una e non si dice quale → ChoosePlaylist; se non ce n'è nessuna, tutta la collezione."""
    root, lists = _rekordbox(path)
    tracks = {t.get("TrackID", ""): t for t in root.iterfind("COLLECTION/TRACK")}
    if playlist is not None:
        keys = next((k for n, k in lists if n == playlist), None)
        if keys is None:
            raise CsvError(f"Nel file non c'è la playlist «{playlist}».")
    elif len(lists) == 1:
        keys = lists[0][1]
    elif lists:
        raise ChoosePlaylist([(n, len(k)) for n, k in lists])
    else:
        keys = list(tracks)
    out, seen = [], set()
    base = os.path.dirname(os.path.abspath(path))
    for k in keys:
        t = tracks.get(k)
        if t is None:
            continue
        loc = t.get("Location", "")
        local = _local(loc, base) if loc else ""
        if local and os.path.splitext(local)[1].lower() in AUDIO_EXT and os.path.isfile(local):
            if local not in seen:
                seen.add(local)
                out.append(local)
            continue
        try:
            dur = float(t.get("TotalTime") or 0)
        except ValueError:
            dur = 0.0
        title, artist = t.get("Name", ""), t.get("Artist", "")
        if not title and loc:
            artist, title = from_filename(urllib.parse.unquote(loc.rsplit("/", 1)[-1]))
        _row(title, artist, seen, out, dur)
    if not out:
        raise CsvError("Nel file di Rekordbox non ho trovato brani.")
    return out
