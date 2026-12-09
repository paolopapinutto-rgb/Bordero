"""Risposte finte di Genius (api.genius.com)."""
import urllib.parse

SONGS = {
    7: {"id": 7, "title": "Two Heads Are Better Than One", "url": "https://genius.com/Cube-two-heads",
        "writer_artists": [{"name": "Ginko"}, {"name": "Naxos"}], "custom_performances": []},
    8: {"id": 8, "title": "Sola", "url": "https://genius.com/x-sola", "writer_artists": [],
        "custom_performances": [{"label": "Composer", "artists": [{"name": "Mario Rossi"}]},
                                {"label": "Lyricist", "artists": [{"name": "Anna Neri"}]}]},
    9: {"id": 9, "title": "Vuoto", "url": "https://genius.com/x-vuoto", "writer_artists": []},
}
HITS = {
    "two heads are better than one cube": [7],
    "two heads are bitter than one cube": [7],
    "sola nessuno": [8],
    "vuoto qualcuno": [9],
}
ARTISTS = {7: "Cube", 8: "Nessuno", 9: "Qualcuno"}


class FakeFetch:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        u = urllib.parse.urlparse(url)
        if u.path == "/search":
            q = " ".join(urllib.parse.parse_qs(u.query)["q"][0].lower().split())
            ids = HITS.get(q, [])
            return {"response": {"hits": [{"type": "song", "result": {
                "id": i, "title": SONGS[i]["title"], "url": SONGS[i]["url"],
                "artist_names": ARTISTS[i], "primary_artist": {"name": ARTISTS[i]}}} for i in ids]}}
        if u.path.startswith("/songs/"):
            return {"response": {"song": SONGS[int(u.path.rsplit("/", 1)[1])]}}
        raise AssertionError(url)
