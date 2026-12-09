"""Risposte finte di Discogs, con la stessa forma di quelle vere."""
import urllib.parse

RELEASES = {
    101: {"id": 101, "title": "Promo", "artists": [{"name": "DJ Uno (2)"}],
          "images": [{"type": "primary", "uri": "https://i.discogs.com/101.jpg"}],
          "extraartists": [
              {"name": "Mastering Man", "role": "Mastered By", "tracks": ""},
              {"name": "Anna Bianchi", "role": "Written-By", "tracks": "A1 to A2"},
              {"name": "Altro Autore", "role": "Written-By", "tracks": "B1"}],
          "tracklist": [
              {"position": "A1", "type_": "track", "title": "Notte Bianca (Club Mix)", "duration": "6:10",
               "extraartists": [{"name": "Luca Verdi*", "role": "Music By, Producer"},
                                {"name": "Sara Neri", "role": "Lyrics By [Uncredited]"}]},
              {"position": "B1", "type_": "track", "title": "Altro Brano", "duration": "5:00"}]},
    102: {"id": 102, "title": "Senza crediti", "artists": [{"name": "DJ Uno"}], "images": [],
          "tracklist": [{"position": "1", "type_": "track", "title": "Notte Bianca", "duration": "3:30"}]},
}
RELEASES[201] = {"id": 201, "title": "Club Classics Vol. 3", "artists": [{"name": "Various"}],
                 "images": [{"type": "secondary", "uri": "https://i.discogs.com/201.jpg"}],
                 "tracklist": [
                     {"position": "1", "type_": "track", "title": "Ball And Chain (Original Mix)",
                      "duration": "8:36", "artists": [{"name": "Wax (14)"}],
                      "extraartists": [{"name": "Mario Cera", "role": "Written-By"}]},
                     {"position": "2", "type_": "track", "title": "Ball & Chain",
                      "duration": "4:00", "artists": [{"name": "Big Mama Thornton"}],
                      "extraartists": [{"name": "Willie Mae Thornton", "role": "Written-By"}]}]}
SEARCH = {("notte bianca", "dj uno"): [102, 101],
          # compilation: con artist=Wax non si trova (l'artista del disco è «Various»)
          ("ball and chain", ""): [201]}
QSEARCH = {}


class FakeFetch:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        u = urllib.parse.urlparse(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/database/search":
            if "q" in q:
                ids = QSEARCH.get(q["q"].lower(), [])
            else:
                ids = SEARCH.get((q.get("track", "").lower(), q.get("artist", "").lower()), [])
            return {"results": [{"id": i, "type": "release", "title": RELEASES[i]["title"]} for i in ids]}
        if u.path.startswith("/releases/"):
            return RELEASES[int(u.path.rsplit("/", 1)[1])]
        if u.path == "/oauth/identity":
            return {"id": 1, "username": "paolo_dj"}
        raise AssertionError(url)


class RejectFetch:
    """Discogs che rifiuta il token, come quello vero (401 con un messaggio JSON)."""

    def __init__(self):
        self.urls = []

    def __call__(self, url):
        import io
        import urllib.error
        self.urls.append(url)
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(
            b'{"message": "You must authenticate to access this resource."}'))
