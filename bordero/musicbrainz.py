"""Autori dei brani da MusicBrainz (https://musicbrainz.org), gratis e senza chiave.

Regole di MusicBrainz: al massimo una richiesta al secondo e un User-Agent che dica
chi siamo. Ogni risposta viene ricordata su disco: rifare la lista non richiede di
nuovo internet.

Per ogni brano:
1. ricerca della registrazione (titolo + artista, o l'ID MusicBrainz dei tag);
2. scelta della più somigliante (titolo, artista, durata) → affidabilità 0–1;
3. dettaglio della registrazione con le opere collegate e i loro autori
   (compositore, autore del testo, autore).
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .store import log
from .text import clean_title, main_artist, similarity

API = "https://musicbrainz.org/ws/2/"
USER_AGENT = f"Bordero/{__version__} ( https://github.com/paolopapinutto-rgb/Bordero )"
MIN_INTERVAL = 1.1          # secondi tra due richieste (MusicBrainz: max 1 al secondo)

COMPOSER_TYPES = {"composer", "writer"}        # «writer» = autore di musica e testo
LYRICIST_TYPES = {"lyricist", "librettist"}


class NetworkError(Exception):
    pass


class BusyError(NetworkError):
    """Il sito è occupato (503/429) anche dopo le attese: il brano va riprovato più tardi."""


class Client:
    """Richieste a un servizio JSON (MusicBrainz, Discogs) con limite di velocità,
    tentativi e memoria su disco."""

    api = API
    service = "MusicBrainz"
    extra_params = {"fmt": "json"}

    def __init__(self, cache_path=None, fetch=None, interval=MIN_INTERVAL):
        self.cache_path = cache_path
        self.cache = {}
        self._fetch = fetch or self._http
        self.interval = interval
        self.sleep = time.sleep
        self.patience = 4            # tentativi in più quando il sito è occupato
        self._lock = threading.Lock()
        self._last = 0.0
        self._dirty = 0
        if cache_path and os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    self.cache = json.load(f)
            except (OSError, ValueError):
                self.cache = {}

    def save(self):
        if not self.cache_path or not self._dirty:
            return
        try:
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            tmp = self.cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.cache, f)
            os.replace(tmp, self.cache_path)
            self._dirty = 0
        except OSError:
            pass

    def headers(self):
        return {"User-Agent": USER_AGENT, "Accept": "application/json"}

    def _http(self, url):
        req = urllib.request.Request(url, headers=self.headers())
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    def get(self, path, **params):
        params.update(self.extra_params)
        url = self.api + path + ("?" + urllib.parse.urlencode(sorted(params.items())) if params else "")
        if url in self.cache:
            return self.cache[url]
        delay = 5.0
        busy = 0
        for attempt in range(8):
            with self._lock:
                wait = self._last + self.interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            try:
                data = self._fetch(url)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    data = None
                    break
                if e.code in (429, 503):
                    # occupato o troppe richieste: si aspetta (quanto dice il sito, se lo dice),
                    # sempre di più, e si rallenta per il resto della ricerca
                    why = _error_text(e)
                    self.interval = min(max(self.interval, 1.0) * 1.5, 4.0)
                    if busy < self.patience:
                        busy += 1
                        try:
                            after = float(e.headers.get("Retry-After") or 0)
                        except (TypeError, ValueError, AttributeError):
                            after = 0
                        wait = min(max(after, delay), 60.0)
                        log(f"{self.service} {e.code} (occupato): aspetto {wait:.0f} s")
                        self.sleep(wait)
                        delay = min(delay * 2, 60.0)
                        continue
                    log(f"{self.service} {e.code} su {path}: {why}")
                    raise BusyError(f"{self.service} è occupato ({e.code}"
                                    f"{': ' + why if why else ''}).") from e
                why = _error_text(e)
                log(f"{self.service} {e.code} su {path}: {why}")
                if e.code in (401, 403) and self.service in ("Discogs", "Genius"):
                    raise NetworkError(f"{self.service} non accetta il token (errore "
                                       f"{e.code}{': ' + why if why else ''}). Controllalo in "
                                       f"Altro → Impostazioni Token con «Prova {self.service}».") from e
                raise NetworkError(f"{self.service} ha risposto {e.code}"
                                   f"{': ' + why if why else ''}") from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt < 2:
                    self.sleep(2.0 * (attempt + 1))
                    continue
                log(f"{self.service} non raggiungibile ({path}): {e}")
                raise NetworkError(f"{self.service} non raggiungibile: controlla internet ({e})") from e
        self.cache[url] = data
        self._dirty += 1
        if self._dirty >= 20:
            self.save()
        return data


def _error_text(e):
    """Il messaggio d'errore che il sito manda insieme al codice (JSON o testo), accorciato."""
    try:
        body = e.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""
    try:
        d = json.loads(body)
        if isinstance(d, dict):
            msg = d.get("message") or d.get("error") or ""
            if isinstance(msg, dict):
                msg = msg.get("message", "")
            return str(msg)[:200]
    except ValueError:
        pass
    return " ".join(body.split())[:200]


def _q(s):
    """Testo per la ricerca Lucene, tra virgolette."""
    s = (s or "").replace("\\", " ").replace('"', " ")
    return '"' + s.strip() + '"'


def _credit_name(rec):
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in rec.get("artist-credit", []))


def _parts(rec, title, artist):
    """(somiglianza del titolo, somiglianza dell'artista) di una registrazione."""
    t = max(similarity(title, rec.get("title", "")),
            similarity(clean_title(title), clean_title(rec.get("title", ""))))
    credit = _credit_name(rec)
    if artist:
        a = max(similarity(artist, credit), similarity(main_artist(artist), main_artist(credit)))
    else:
        a = 0.5
    return t, a


def score_candidate(rec, title, artist, duration):
    """0–1: quanto la registrazione trovata somiglia al brano."""
    t, a = _parts(rec, title, artist)
    length = (rec.get("length") or 0) / 1000.0
    if duration and length:
        d = max(0.0, 1.0 - abs(duration - length) / 20.0)
    else:
        d = 0.5
    return 0.45 * t + 0.35 * a + 0.20 * d


def search(client, title, artist, duration=0.0, limit=10):
    """Registrazioni candidate, dalla più somigliante: [(punteggio, registrazione)]."""
    q = "recording:" + _q(clean_title(title))
    if artist:
        q += " AND artist:" + _q(main_artist(artist))
    data = client.get("recording", query=q, limit=limit) or {}
    recs = data.get("recordings", [])
    if not recs and artist:                       # artista scritto diversamente
        data = client.get("recording", query="recording:" + _q(clean_title(title)), limit=limit) or {}
        recs = data.get("recordings", [])
    out = [(score_candidate(r, title, artist, duration), r) for r in recs]
    out.sort(key=lambda x: (-x[0], -(x[1].get("score") or 0)))
    return out


def credits(client, recording_id):
    """Autori delle opere collegate a una registrazione."""
    rec = client.get("recording/" + recording_id,
                     inc="artist-credits+work-rels+work-level-rels+artist-rels") or {}
    composers, lyricists, works, iswcs = [], [], [], []
    for rel in rec.get("relations", []):
        if rel.get("target-type") != "work" or rel.get("type") != "performance":
            continue
        work = rel.get("work") or {}
        works.append({"id": work.get("id", ""), "title": work.get("title", "")})
        iswcs += work.get("iswcs") or []
        for wr in work.get("relations", []):
            if wr.get("target-type") != "artist":
                continue
            name = (wr.get("artist") or {}).get("name", "")
            typ = wr.get("type", "")
            if typ in COMPOSER_TYPES:
                composers.append(name)
            if typ in LYRICIST_TYPES:
                lyricists.append(name)
    return {"title": rec.get("title", ""), "artist": _credit_name(rec),
            "length": (rec.get("length") or 0) / 1000.0, "works": works,
            "composers": composers, "lyricists": lyricists, "iswc": iswcs}


def _work_people(work):
    composers, lyricists = [], []
    for wr in work.get("relations", []) or []:
        if wr.get("target-type") != "artist":
            continue
        name = (wr.get("artist") or {}).get("name", "")
        if wr.get("type") in COMPOSER_TYPES:
            composers.append(name)
        if wr.get("type") in LYRICIST_TYPES:
            lyricists.append(name)
    return composers, lyricists


def search_work(client, title, artist):
    """Seconda strada: l'opera cercata per titolo (e per artista collegato). Utile quando
    le registrazioni trovate non hanno l'opera collegata. → (affidabilità, opera completa)."""
    t = clean_title(title)
    queries = []
    if artist:
        queries.append("work:" + _q(t) + " AND artist:" + _q(main_artist(artist)))
    queries.append("work:" + _q(t))
    for qi, q in enumerate(queries):
        data = client.get("work", query=q, limit=5) or {}
        works = data.get("works", [])
        scored = []
        for w in works:
            ts = max(similarity(t, w.get("title", "")), similarity(title, w.get("title", "")))
            if ts < 0.85:
                continue
            # con l'artista nella ricerca l'opera è sua; senza, è solo un titolo uguale
            scored.append(((0.9 if qi == 0 and artist else 0.6) * ts, w))
        scored.sort(key=lambda x: -x[0])
        for sc, w in scored[:2]:
            full = client.get("work/" + w["id"], inc="artist-rels") or {}
            comp, lyr = _work_people(full)
            if comp or lyr:
                full["_composers"], full["_lyricists"] = comp, lyr
                return round(sc, 3), full
    return 0.0, None


def lookup(client, title, artist, duration=0.0, mb_recording=""):
    """Autori di un brano. → dizionario con composers, lyricists, confidence (0–1),
    mb_recording, work_title, iswc, note."""
    res = {"composers": [], "lyricists": [], "confidence": 0.0, "mb_recording": "",
           "work_title": "", "iswc": "", "note": ""}
    if mb_recording:                       # brano già riconosciuto (es. con Picard)
        c = credits(client, mb_recording)
        if c["title"]:
            res.update(composers=c["composers"], lyricists=c["lyricists"], confidence=1.0,
                       mb_recording=mb_recording,
                       work_title=c["works"][0]["title"] if c["works"] else "",
                       iswc=", ".join(c["iswc"]))
            if not c["composers"] and not c["lyricists"]:
                res["note"] = "su MusicBrainz il brano non ha ancora gli autori"
            return res
    cands = search(client, title, artist, duration)
    if not cands:
        return _by_work(client, title, artist, res)
    # gli autori sono dell'opera, non della singola versione: se la registrazione più
    # simile (es. il radio edit) non ha l'opera collegata, vanno bene anche le altre
    # versioni con lo stesso titolo e lo stesso artista, di qualunque durata
    best = cands[0][0]
    tried = 0
    for sc, rec in cands:
        t, a = _parts(rec, title, artist)
        same_work = t >= 0.85 and (a >= 0.75 or not artist)
        if tried >= 6 or not (sc >= best - 0.08 or same_work):
            continue
        tried += 1
        c = credits(client, rec["id"])
        if c["composers"] or c["lyricists"]:
            conf = sc if sc >= best - 0.08 else 0.55 * t + 0.45 * a
            res.update(composers=c["composers"], lyricists=c["lyricists"], confidence=round(conf, 3),
                       mb_recording=rec["id"],
                       work_title=c["works"][0]["title"] if c["works"] else "",
                       iswc=", ".join(c["iswc"]))
            return res
    return _by_work(client, title, artist, res, best, cands[0][1]["id"])


def _by_work(client, title, artist, res, best=0.0, rec_id=""):
    """Ultima strada: cerca direttamente l'opera."""
    sc, work = search_work(client, title, artist)
    if work:
        res.update(composers=work["_composers"], lyricists=work["_lyricists"], confidence=sc,
                   mb_recording=rec_id, work_title=work.get("title", ""),
                   iswc=", ".join(work.get("iswcs") or []), note="autori trovati cercando l'opera")
        return res
    if rec_id:
        res.update(confidence=round(best, 3), mb_recording=rec_id,
                   note="trovato su MusicBrainz, ma senza autori")
    else:
        res["note"] = "non trovato su MusicBrainz"
    return res
