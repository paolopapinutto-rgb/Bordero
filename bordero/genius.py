"""Autori da Genius (https://genius.com), dopo Discogs e MusicBrainz.

Serve un token gratuito: su https://genius.com/api-clients si crea un «API client» (nome e
sito qualsiasi) e si preme «Generate Access Token»; il «Client Access Token» si incolla in
Altro → Impostazioni Token.

Genius ha gli autori nella scheda del brano («writer_artists»), di solito senza distinguere
musica e testo: vanno tutti tra i compositori. Sono dati inseriti dagli utenti di Genius, quindi
il brano resta giallo (da controllare)."""
import urllib.parse

from .musicbrainz import Client as _JsonClient
from .musicbrainz import USER_AGENT
from .text import clean_title, main_artist, similarity

API = "https://api.genius.com/"
TOKEN_PAGE = "https://genius.com/api-clients"
MIN_INTERVAL = 0.5
MAX_CONFIDENCE = 0.8          # dati inseriti dagli utenti: mai verde da soli


class Client(_JsonClient):
    api = API
    service = "Genius"
    extra_params = {}

    def __init__(self, token, cache_path=None, fetch=None, interval=MIN_INTERVAL):
        super().__init__(cache_path, fetch=fetch, interval=interval)
        self.token = (token or "").strip()

    def headers(self):
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        return h


def search_url(title, artist):
    return "https://genius.com/search?q=" + urllib.parse.quote(f"{clean_title(title)} {artist}".strip())


def _people(song):
    """(compositori, autori del testo) dalla scheda del brano."""
    comp, lyr = [], []
    for perf in song.get("custom_performances") or []:
        label = (perf.get("label") or "").lower()
        names = [a.get("name", "") for a in perf.get("artists") or [] if a.get("name")]
        if any(w in label for w in ("lyric", "words", "testo")):
            lyr += names
        elif any(w in label for w in ("compos", "music by", "songwriter", "written")):
            comp += names
    for a in song.get("writer_artists") or []:
        n = a.get("name", "")
        if n and n not in comp and n not in lyr:
            comp.append(n)

    def uniq(xs):
        out = []
        for x in xs:
            if x not in out:
                out.append(x)
        return out
    return uniq(comp), uniq(lyr)


def lookup(client, title, artist, duration=0):
    """Come discogs.lookup: {"composers", "lyricists", "confidence", "note", "work_title",
    "genius_url"}."""
    res = {"composers": [], "lyricists": [], "confidence": 0.0, "note": "", "work_title": "",
           "genius_url": ""}
    if not client.token:
        res["note"] = "Genius: manca il token"
        return res
    q = f"{clean_title(title)} {main_artist(artist)}".strip()
    data = client.get("search", q=q) or {}
    best = None
    for hit in (data.get("response") or {}).get("hits", []):
        if hit.get("type") != "song":
            continue
        r = hit.get("result") or {}
        t = max(similarity(title, r.get("title", "")),
                similarity(clean_title(title), clean_title(r.get("title", ""))))
        if t < 0.85:
            continue
        credit = r.get("artist_names") or (r.get("primary_artist") or {}).get("name", "")
        if artist:
            a = max(similarity(artist, credit), similarity(main_artist(artist), main_artist(credit)))
            if a < 0.6:                       # stesso titolo, altro artista
                continue
        else:
            a = 0.5
        score = 0.55 * t + 0.45 * a
        if best is None or score > best[0]:
            best = (score, r)
    if best is None:
        res["note"] = "non trovato su Genius"
        return res
    score, r = best
    song = ((client.get(f"songs/{r['id']}") or {}).get("response") or {}).get("song") or {}
    comp, lyr = _people(song)
    res["genius_url"] = song.get("url") or r.get("url", "")
    res["work_title"] = song.get("title") or r.get("title", "")
    if not (comp or lyr):
        res["note"] = "trovato su Genius, ma senza autori"
        return res
    res.update(composers=comp, lyricists=lyr, confidence=round(min(score, MAX_CONFIDENCE), 3),
               note="autori da Genius (da controllare)" +
                    ("" if lyr else ": musica e testo non distinti"))
    return res
