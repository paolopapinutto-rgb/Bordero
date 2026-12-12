"""Lettura dei tag dei file audio (solo lettura: i file non vengono modificati)."""
import os

from .text import from_filename

AUDIO_EXT = (".mp3", ".flac", ".m4a", ".mp4", ".aac", ".wav", ".aif", ".aiff", ".ogg",
             ".opus", ".wma", ".alac")


def _first(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    if hasattr(v, "text"):                      # frame ID3
        t = v.text
        v = t[0] if isinstance(t, (list, tuple)) and t else t
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    return str(v).strip()


def _all(v):
    if v is None:
        return []
    if hasattr(v, "text"):
        v = v.text
    if not isinstance(v, (list, tuple)):
        v = [v]
    out = []
    for x in v:
        if isinstance(x, bytes):
            x = x.decode("utf-8", "replace")
        out += [p.strip() for p in str(x).replace("\x00", "/").split("/") if p.strip()]
    return out


def _id3(tags, info):
    g = tags.get
    info["title"] = _first(g("TIT2"))
    info["artist"] = _first(g("TPE1"))
    info["album"] = _first(g("TALB"))
    info["composers"] = _all(g("TCOM"))
    info["lyricists"] = _all(g("TEXT"))
    info["isrc"] = _first(g("TSRC"))
    ufid = tags.get("UFID:http://musicbrainz.org")
    if ufid is not None:
        info["mb_recording"] = ufid.data.decode("ascii", "replace")
    info["has_cover"] = any(k.startswith("APIC") for k in tags.keys())


def _vorbis(tags, info):
    def g(k):
        for key in (k, k.upper(), k.lower()):
            if key in tags:
                return tags[key]
        return None
    info["title"] = _first(g("title"))
    info["artist"] = _first(g("artist"))
    info["album"] = _first(g("album"))
    info["composers"] = _all(g("composer"))
    info["lyricists"] = _all(g("lyricist"))
    info["isrc"] = _first(g("isrc"))
    info["mb_recording"] = _first(g("musicbrainz_trackid"))


def _mp4(tags, info):
    g = tags.get
    info["title"] = _first(g("\xa9nam"))
    info["artist"] = _first(g("\xa9ART"))
    info["album"] = _first(g("\xa9alb"))
    info["composers"] = _all(g("\xa9wrt"))
    lyr = g("----:com.apple.iTunes:LYRICIST")
    info["lyricists"] = _all(lyr)
    mb = g("----:com.apple.iTunes:MusicBrainz Track Id")
    info["mb_recording"] = _first(mb)
    info["isrc"] = _first(g("----:com.apple.iTunes:ISRC"))
    info["has_cover"] = bool(g("covr"))


def read_tags(path):
    """Tag del brano → dizionario. Se mancano titolo o artista si ricavano dal nome
    del file. Non solleva eccezioni: un file illeggibile ha "error"."""
    info = {"path": path, "title": "", "artist": "", "album": "", "composers": [],
            "lyricists": [], "duration": 0.0, "isrc": "", "mb_recording": "",
            "has_cover": False, "error": ""}
    try:
        import mutagen
        from mutagen.id3 import ID3
        f = mutagen.File(path)
        if f is None:
            info["error"] = "formato non riconosciuto"
        else:
            if getattr(f, "info", None) is not None:
                info["duration"] = float(getattr(f.info, "length", 0.0) or 0.0)
            tags = f.tags
            if isinstance(tags, ID3):
                _id3(tags, info)
            elif tags is not None and type(tags).__name__ == "MP4Tags":
                _mp4(tags, info)
            elif tags is not None:
                _vorbis(tags, info)
            pics = getattr(f, "pictures", None)       # FLAC
            if tags is not None and hasattr(tags, "keys") and any(
                    str(k).upper().startswith("APIC") for k in tags.keys()):
                info["has_cover"] = True
            if pics:
                info["has_cover"] = True
            if tags is not None and not info["has_cover"]:
                for k in ("metadata_block_picture", "METADATA_BLOCK_PICTURE"):
                    if k in tags:
                        info["has_cover"] = True
    except ImportError:
        info["error"] = "manca la libreria mutagen"
    except Exception as e:  # noqa: BLE001  un file rovinato non deve fermare la lettura
        info["error"] = f"tag illeggibili ({type(e).__name__})"
    if not info["title"] or not info["artist"]:
        artist, title = from_filename(path)
        # titolo e artista tutti e due dal nome «X - Y»: si possono invertire (Titolo - Artista)
        info["names_from_file"] = bool(not info["title"] and not info["artist"] and artist)
        info["title"] = info["title"] or title
        info["artist"] = info["artist"] or artist
        info["from_filename"] = True
    return info


def scan(folders, recursive=True):
    """File audio nelle cartelle (e sottocartelle), in ordine, senza doppioni."""
    out, seen = [], set()
    for folder in folders:
        if os.path.isfile(folder):
            items = [folder]
        elif recursive:
            items = []
            for root, dirs, files in os.walk(folder):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                items += [os.path.join(root, f) for f in sorted(files)]
        else:
            items = [os.path.join(folder, f) for f in sorted(os.listdir(folder))]
        for p in items:
            name = os.path.basename(p)
            if name.startswith(".") or not name.lower().endswith(AUDIO_EXT):
                continue
            key = os.path.normcase(os.path.abspath(p))
            if key not in seen:
                seen.add(key)
                out.append(p)
    return out
