"""Risposte finte di MusicBrainz, con la stessa forma di quelle vere (fmt=json)."""
import re
import urllib.error
import urllib.parse

from bordero.text import norm

DAFT = [{"name": "Daft Punk", "joinphrase": " feat. ", "artist": {"id": "a1", "name": "Daft Punk"}},
        {"name": "Pharrell Williams", "joinphrase": "", "artist": {"id": "a2", "name": "Pharrell Williams"}}]


def _artist(name):
    return {"id": "x-" + name, "name": name, "sort-name": name}


RECORDINGS = {
    "rec-lucky": {
        "id": "rec-lucky", "title": "Get Lucky", "length": 369000, "artist-credit": DAFT,
        "releases": [{"id": "rel-bootleg", "status": "Bootleg", "date": "2013"},
                     {"id": "rel-ram", "status": "Official", "date": "2013-05-17"}],
        "relations": [{"type": "performance", "target-type": "work", "direction": "forward",
                       "work": {"id": "w-lucky", "title": "Get Lucky", "iswc": None,
                                "iswcs": ["T-912.010.736-5"],
                                "relations": [
                                    {"type": "writer", "target-type": "artist", "artist": _artist("Thomas Bangalter")},
                                    {"type": "writer", "target-type": "artist", "artist": _artist("Guy-Manuel de Homem-Christo")},
                                    {"type": "writer", "target-type": "artist", "artist": _artist("Pharrell Williams")},
                                    {"type": "writer", "target-type": "artist", "artist": _artist("Nile Rodgers")},
                                    {"type": "arranger", "target-type": "artist", "artist": _artist("Qualcuno")}]}}]},
    "rec-lucky-radio": {
        "id": "rec-lucky-radio", "title": "Get Lucky (radio edit)", "length": 248000,
        "artist-credit": DAFT, "relations": []},
    "rec-volare": {
        "id": "rec-volare", "title": "Nel blu, dipinto di blu", "length": 211000,
        "artist-credit": [{"name": "Domenico Modugno", "joinphrase": "", "artist": {"id": "m", "name": "Domenico Modugno"}}],
        "relations": [{"type": "performance", "target-type": "work",
                       "work": {"id": "w-volare", "title": "Nel blu, dipinto di blu", "iswcs": [],
                                "relations": [
                                    {"type": "composer", "target-type": "artist", "artist": _artist("Domenico Modugno")},
                                    {"type": "lyricist", "target-type": "artist", "artist": _artist("Franco Migliacci")},
                                    {"type": "lyricist", "target-type": "artist", "artist": _artist("Domenico Modugno")}]}}]},
    "rec-white": {
        "id": "rec-white", "title": "Untitled", "length": 300000,
        "artist-credit": [{"name": "Unknown Artist", "joinphrase": ""}], "relations": []},
}


def _summary(rid, score):
    r = dict(RECORDINGS[rid])
    r.pop("relations", None)
    r["score"] = score
    return r


WORKS = {
    "w-sole": {"id": "w-sole", "title": "'O sole mio", "iswcs": ["T-000.000.001-0"],
               "relations": [
                   {"type": "composer", "target-type": "artist", "artist": _artist("Eduardo di Capua")},
                   {"type": "lyricist", "target-type": "artist", "artist": _artist("Giovanni Capurro")}]},
}
WORK_SEARCHES = {("o sole mio", "luciano pavarotti"): [], ("o sole mio", ""): ["w-sole"]}

SEARCHES = {
    ("o sole mio", "luciano pavarotti"): [("rec-white", 70)],
    ("get lucky", "daft punk"): [("rec-lucky-radio", 100), ("rec-lucky", 98)],
    ("nel blu, dipinto di blu", "domenico modugno"): [("rec-volare", 100)],
    ("untitled", "unknown artist"): [("rec-white", 90)],
}


class FakeFetch:
    """Al posto della rete: risponde come MusicBrainz e conta le richieste."""

    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        u = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(u.query)
        path = u.path.split("/ws/2/", 1)[1]
        if path == "recording":
            query = q["query"][0]
            t = re.search(r'recording:"([^"]*)"', query)
            a = re.search(r'artist:"([^"]*)"', query)
            key = (norm(t.group(1) if t else ""), norm(a.group(1) if a else ""))
            hits = next((v for k, v in SEARCHES.items() if (norm(k[0]), norm(k[1])) == key), [])
            return {"count": len(hits), "recordings": [_summary(r, s) for r, s in hits]}
        if path == "work":
            query = q["query"][0]
            t = re.search(r'work:"([^"]*)"', query)
            a = re.search(r'artist:"([^"]*)"', query)
            key = (norm(t.group(1) if t else ""), norm(a.group(1) if a else ""))
            ids = next((v for k, v in WORK_SEARCHES.items() if (norm(k[0]), norm(k[1])) == key), [])
            return {"count": len(ids), "works": [{"id": i, "title": WORKS[i]["title"], "score": 100}
                                                 for i in ids]}
        if path.startswith("work/"):
            return WORKS[path.split("/", 1)[1]]
        if path.startswith("recording/"):
            rid = path.split("/", 1)[1]
            if rid not in RECORDINGS:
                raise urllib.error.HTTPError(url, 404, "not found", {}, None)
            return RECORDINGS[rid]
        raise AssertionError("richiesta inattesa: " + url)


class BusyFetch(FakeFetch):
    """MusicBrainz occupato: risponde 503 per le richieste che contengono una delle parole
    indicate (o per tutte, le prime `times` volte), poi come FakeFetch."""

    def __init__(self, words=(), times=0, retry_after="3"):
        super().__init__()
        self.words, self.times, self.retry_after = [w.lower() for w in words], times, retry_after
        self.busy = 0

    def __call__(self, url):
        import io
        import urllib.error
        low = urllib.parse.unquote_plus(url).lower()
        if (self.times and self.busy < self.times) or any(w in low for w in self.words):
            self.busy += 1
            self.urls.append(url)
            raise urllib.error.HTTPError(url, 503, "busy", {"Retry-After": self.retry_after},
                                         io.BytesIO(b"The MusicBrainz web server is currently busy."))
        return super().__call__(url)
