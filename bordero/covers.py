"""Copertine: trovate su Cover Art Archive (MusicBrainz) o Discogs e scritte nei tag.

Regola: si scrive SOLO nei file che non hanno già una copertina. Il suono non viene
toccato: cambia solo la parte dei tag.
"""
import base64
import time
import urllib.error
import urllib.request

from .musicbrainz import USER_AGENT

CAA = "https://coverartarchive.org/release/{}/front-500"
SUPPORTED = (".mp3", ".wav", ".aif", ".aiff", ".flac", ".m4a", ".mp4", ".aac", ".alac", ".ogg", ".opus")


def _mime(data):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def fetch_image(url, headers=None, timeout=20):
    """Immagine (bytes) da un indirizzo, oppure None se non c'è."""
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            return data if _mime(data) else None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 502, 503) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            return None
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt < 2:
                time.sleep(2)
                continue
            return None
    return None


def find_cover(row, mb_client=None, dg_client=None, fetch=None):
    """(immagine, fonte) per un brano, oppure (None, motivo)."""
    fetch = fetch or fetch_image
    if mb_client is not None and row.mb_recording:
        rec = mb_client.get("recording/" + row.mb_recording, inc="releases") or {}
        rels = rec.get("releases", []) or []
        rels.sort(key=lambda r: (r.get("status") != "Official", r.get("date") or "9999"))
        for rel in rels[:3]:
            data = fetch(CAA.format(rel["id"]))
            if data:
                return data, "Cover Art Archive"
    if dg_client is not None and dg_client.token and row.discogs_release:
        rel = dg_client.get(f"releases/{row.discogs_release}") or {}
        imgs = rel.get("images", []) or []
        imgs.sort(key=lambda i: i.get("type") != "primary")
        for img in imgs[:1]:
            data = fetch(img.get("uri", ""), {"Authorization": "Discogs token=" + dg_client.token})
            if data:
                return data, "Discogs"
    if not row.mb_recording and not row.discogs_release:
        return None, "brano non riconosciuto: cerca prima gli autori"
    return None, "nessuna copertina trovata"


def has_cover(path):
    from .tags import read_tags
    return read_tags(path).get("has_cover", False)


def write_cover(path, data):
    """Scrive la copertina nel file se non ne ha già una. → True se l'ha scritta."""
    import mutagen
    from mutagen.id3 import APIC, ID3
    mime = _mime(data)
    if not mime:
        raise ValueError("immagine non valida")
    ext = path.lower().rsplit(".", 1)[-1]
    if "." + ext not in SUPPORTED:
        return False
    if has_cover(path):
        return False
    f = mutagen.File(path)
    if f is None:
        return False
    kind = type(f).__name__
    if kind in ("MP3", "WAVE", "AIFF") or isinstance(f.tags, ID3):
        if f.tags is None:
            f.add_tags()
        f.tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
        if kind == "MP3":
            f.save(v2_version=3)
        else:
            f.save()
        return True
    if kind == "FLAC":
        from mutagen.flac import Picture
        pic = Picture()
        pic.type, pic.mime, pic.desc, pic.data = 3, mime, "Cover", data
        f.add_picture(pic)
        f.save()
        return True
    if kind == "MP4":
        from mutagen.mp4 import MP4Cover
        fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
        if f.tags is None:
            f.add_tags()
        f.tags["covr"] = [MP4Cover(data, imageformat=fmt)]
        f.save()
        return True
    if kind in ("OggVorbis", "OggOpus"):
        from mutagen.flac import Picture
        pic = Picture()
        pic.type, pic.mime, pic.desc, pic.data = 3, mime, "Cover", data
        f["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
        f.save()
        return True
    return False
