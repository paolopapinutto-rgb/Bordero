"""Copertine: trovate su Cover Art Archive (MusicBrainz) o Discogs e scritte nei tag.

Regole: si scrive SOLO nei file WAV, AIFF e MP3, e solo se non hanno già una copertina.
Gli altri formati (FLAC, M4A, OGG…) non vengono mai toccati. Il suono non cambia:
cambia solo la parte dei tag.
"""
import time
import urllib.error
import urllib.request

from .musicbrainz import USER_AGENT

CAA = "https://coverartarchive.org/release/{}/front-500"
SUPPORTED = (".mp3", ".wav", ".aif", ".aiff")      # copertine solo in questi formati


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


def find_covers(row, mb_client=None, dg_client=None, fetch=None, limit=8):
    """Tutte le copertine trovate per un brano (al massimo `limit`, senza doppioni):
    ([{"data", "source"}...], motivo se non ne trova nessuna)."""
    fetch = fetch or fetch_image
    out, seen = [], set()

    def add(data, source):
        if data and data not in seen and len(out) < limit:
            seen.add(data)
            out.append({"data": data, "source": source})
    if mb_client is not None and row.mb_recording:
        rec = mb_client.get("recording/" + row.mb_recording, inc="releases") or {}
        rels = rec.get("releases", []) or []
        rels.sort(key=lambda r: (r.get("status") != "Official", r.get("date") or "9999"))
        for rel in rels[:6]:
            if len(out) >= limit:
                break
            add(fetch(CAA.format(rel["id"])), "Cover Art Archive")
    if dg_client is not None and dg_client.token and row.discogs_release:
        rel = dg_client.get(f"releases/{row.discogs_release}") or {}
        imgs = rel.get("images", []) or []
        imgs.sort(key=lambda i: i.get("type") != "primary")
        for img in imgs[:4]:
            if len(out) >= limit:
                break
            add(fetch(img.get("uri", ""), {"Authorization": "Discogs token=" + dg_client.token}),
                "Discogs")
    if out:
        return out, ""
    if not row.mb_recording and not row.discogs_release:
        return [], "brano non riconosciuto: cerca prima gli autori"
    return [], "nessuna copertina trovata"


def read_cover(path):
    """La copertina che il file ha già nei tag (bytes), oppure None."""
    try:
        import mutagen
        f = mutagen.File(path)
    except Exception:  # noqa: BLE001
        return None
    tags = getattr(f, "tags", None)
    if not tags:
        return None
    for frame in (tags.getall("APIC") if hasattr(tags, "getall") else []):
        if frame.data:
            return frame.data
    pics = getattr(f, "pictures", None) or []          # FLAC
    if pics:
        return pics[0].data
    for k in ("covr",):                                 # M4A
        if k in tags and tags[k]:
            return bytes(tags[k][0])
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


def write_cover(path, data, replace=False):
    """Scrive la copertina nel file se non ne ha già una (con replace=True sostituisce quella
    che c'è). → True se l'ha scritta."""
    import mutagen
    from mutagen.id3 import APIC, ID3
    mime = _mime(data)
    if not mime:
        raise ValueError("immagine non valida")
    ext = path.lower().rsplit(".", 1)[-1]
    if "." + ext not in SUPPORTED:
        return False
    if has_cover(path) and not replace:
        return False
    f = mutagen.File(path)
    if f is None:
        return False
    kind = type(f).__name__
    if kind in ("MP3", "WAVE", "AIFF"):
        if f.tags is None:
            f.add_tags()
        if replace:
            f.tags.delall("APIC")
        f.tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
        if kind == "MP3":
            f.save(v2_version=3)
        else:
            f.save()
        return True
    return False
