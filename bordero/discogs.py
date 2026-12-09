"""Autori da Discogs (https://www.discogs.com), di riserva quando MusicBrainz non li ha.

Serve un token personale, gratuito: si crea su discogs.com → Impostazioni →
Sviluppatori → «Generate new token», e si incolla nelle impostazioni dell'app.
Con il token Discogs permette 60 richieste al minuto.

Gli autori sono nei crediti: per ogni traccia («Written-By», «Composed By», «Music By»,
«Lyrics By», «Words By») oppure per tutta la release (con l'elenco delle tracce a cui
valgono).
"""
import re

from .musicbrainz import Client as _JsonClient
from .musicbrainz import USER_AGENT
from .text import clean_title, main_artist, similarity

API = "https://api.discogs.com/"
TOKEN_PAGE = "https://www.discogs.com/settings/developers"
MIN_INTERVAL = 1.05            # 60 richieste al minuto con il token

COMPOSER_ROLES = {"written-by", "written by", "composed by", "music by", "songwriter", "composer",
                  "written-by, composed by"}
LYRICIST_ROLES = {"lyrics by", "words by", "lyricist", "text by", "libretto by"}


class Client(_JsonClient):
    api = API
    service = "Discogs"
    extra_params = {}

    def __init__(self, token, cache_path=None, fetch=None, interval=MIN_INTERVAL):
        super().__init__(cache_path, fetch=fetch, interval=interval)
        self.token = (token or "").strip()

    def headers(self):
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.token:
            h["Authorization"] = "Discogs token=" + self.token
        return h


def _clean_name(name):
    """«Nile Rodgers (2)» → «Nile Rodgers»; «Prince*» → «Prince»."""
    name = re.sub(r"\s+\(\d+\)$", "", (name or "").strip())
    return name.rstrip("*").strip()


def _roles(role):
    """«Written-By [Uncredited], Producer» → {"written-by", "producer"}."""
    role = re.sub(r"\[[^\]]*\]", "", role or "")
    return {r.strip().lower() for r in role.split(",") if r.strip()}


def _positions(spec):
    """«A1, A3 to A5» → {"A1", "A3", "A4", "A5"}; vuoto = tutte le tracce (None)."""
    spec = (spec or "").strip()
    if not spec:
        return None
    out = set()
    for part in re.split(r"\s*,\s*", spec):
        m = re.match(r"^([A-Za-z]*)(\d+)\s+to\s+([A-Za-z]*)(\d+)$", part)
        if m and m.group(1) == m.group(3):
            for n in range(int(m.group(2)), int(m.group(4)) + 1):
                out.add(f"{m.group(1)}{n}")
        else:
            out.add(part)
    return out


def _people(credits, position=None):
    composers, lyricists = [], []
    for c in credits or []:
        pos = _positions(c.get("tracks"))
        if position is not None and pos is not None and position not in pos:
            continue
        roles = _roles(c.get("role"))
        name = _clean_name(c.get("name"))
        if roles & COMPOSER_ROLES:
            composers.append(name)
        if roles & LYRICIST_ROLES:
            lyricists.append(name)
    return composers, lyricists


def _secs(dur):
    m = re.match(r"^(\d+):(\d{2})$", (dur or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _artist_names(artists):
    return " ".join(_clean_name(a.get("name")) for a in artists or [])


def _release_ids(client, title, artist, limit):
    """Release candidate, in ordine, da più ricerche: titolo + artista, ricerca libera,
    solo titolo (per le compilation, dove l'artista del disco è «Various»)."""
    t = clean_title(title)
    queries = []
    if artist:
        queries.append({"type": "release", "track": t, "artist": main_artist(artist)})
        queries.append({"type": "release", "q": f"{main_artist(artist)} {t}"})
    queries.append({"type": "release", "track": t})
    seen = []
    for q in queries:
        data = client.get("database/search", per_page=10, **q) or {}
        for r in data.get("results", []):
            if r.get("type", "release") == "release" and r.get("id") not in seen:
                seen.append(r.get("id"))
            if len(seen) >= limit:
                return seen
        if seen and len(seen) >= 3:          # già abbastanza candidati dalla ricerca precisa
            return seen
    return seen


def lookup(client, title, artist, duration=0.0, max_releases=8):
    """Autori di un brano da Discogs. Stessa forma del risultato di MusicBrainz, con
    discogs_release al posto di mb_recording."""
    res = {"composers": [], "lyricists": [], "confidence": 0.0, "discogs_release": "",
           "work_title": "", "iswc": "", "note": "", "cover_url": ""}
    if not client.token:
        res["note"] = "Discogs: manca il token"
        return res
    ids = _release_ids(client, title, artist, max_releases)
    if not ids:
        res["note"] = "non trovato su Discogs"
        return res
    best_found = None
    for rid in ids:
        rel = client.get(f"releases/{rid}") or {}
        for tr in rel.get("tracklist", []):
            if tr.get("type_", "track") != "track":
                continue
            t = max(similarity(title, tr.get("title", "")),
                    similarity(clean_title(title), clean_title(tr.get("title", ""))))
            if t < 0.85:
                continue
            credit = _artist_names(tr.get("artists")) or _artist_names(rel.get("artists"))
            if artist:
                a = max(similarity(artist, credit), similarity(main_artist(artist), main_artist(credit)))
                if a < 0.6:                   # stesso titolo, altro artista
                    continue
            else:
                a = 0.5
            d = _secs(tr.get("duration"))
            dsc = max(0.0, 1.0 - abs(duration - d) / 20.0) if (duration and d) else 0.5
            score = 0.45 * t + 0.35 * a + 0.20 * dsc
            comp, lyr = _people(tr.get("extraartists"))
            c2, l2 = _people(rel.get("extraartists"), tr.get("position"))
            comp, lyr = comp + c2, lyr + l2
            imgs = rel.get("images") or []
            cover = next((i.get("uri") for i in imgs if i.get("type") == "primary"),
                         imgs[0].get("uri", "") if imgs else "")
            cand = (score, comp, lyr, rel, tr, cover)
            if comp or lyr:
                if best_found is None or score > best_found[0]:
                    best_found = cand
            elif not res["discogs_release"]:
                res.update(discogs_release=str(rel.get("id", "")), cover_url=cover,
                           confidence=round(score, 3))
        if best_found is not None and best_found[0] >= 0.85:
            break
    if best_found is None:
        res["note"] = "trovato su Discogs, ma senza autori" if res["discogs_release"] \
            else "non trovato su Discogs"
        return res
    score, comp, lyr, rel, tr, cover = best_found
    res.update(composers=comp, lyricists=lyr, confidence=round(min(score, 0.95), 3),
               discogs_release=str(rel.get("id", "")), work_title=tr.get("title", ""),
               cover_url=cover, note="autori da Discogs")
    return res
