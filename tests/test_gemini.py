"""Gemini con risposte finte: scelta del modello, ricerca web, errori."""
import io
import json
import urllib.error

import pytest

from bordero import gemini


def _resp(obj):
    return json.dumps(obj).encode("utf-8")


ANSWER = {"title": "Living on My Own", "artist": "Freddie Mercury", "original_title": "",
          "original_artist": "", "note": "Corretto il nome dell'artista e tolte le note da DJ."}


class Fake:
    def __init__(self, models=("models/gemini-3.5-flash-lite", "models/gemini-3.6-flash",
                               "models/gemini-3.6-flash-lite", "models/text-embedding-004"),
                 answer=ANSWER, text=None, fail=None, fail_web=False):
        self.models, self.answer, self.text = models, answer, text
        self.fail, self.fail_web = fail, fail_web
        self.reqs = []

    def __call__(self, req):
        self.reqs.append(req)
        if self.fail:
            raise urllib.error.HTTPError(req.full_url, self.fail, "x", {}, io.BytesIO(b""))
        if req.full_url.endswith("pageSize=200"):
            return _resp({"models": [{"name": m, "supportedGenerationMethods": ["generateContent"]}
                                     for m in self.models]})
        body = json.loads(req.data)
        if self.fail_web and "tools" in body:
            raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(b""))
        text = self.text if self.text is not None else \
            "Ecco il risultato:\n```json\n" + json.dumps(self.answer) + "\n```"
        return _resp({"candidates": [{
            "content": {"parts": [{"text": text}]},
            "groundingMetadata": {"groundingChunks": [
                {"web": {"uri": "https://example.org/a", "title": "discogs.com"}},
                {"web": {"uri": "https://example.org/a", "title": "discogs.com"}},
                {"web": {"uri": "https://example.org/b", "title": "wikipedia.org"}}]}}]})


def test_correct_with_web_search():
    f = Fake()
    c = gemini.Client(" chiave ", fetch=f)
    res = c.correct("Living on my own grid&edit", "Freddi Mercury")
    assert res["title"] == "Living on My Own" and res["artist"] == "Freddie Mercury"
    assert res["sources"] == [("discogs.com", "https://example.org/a"),
                              ("wikipedia.org", "https://example.org/b")]
    gen = f.reqs[-1]
    assert c.model == "gemini-3.5-flash-lite"                 # quello indicato da Google
    assert gen.full_url.endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert gen.get_header("X-goog-api-key") == "chiave"       # chiave nell'intestazione, non nell'indirizzo
    assert "chiave" not in gen.full_url
    body = json.loads(gen.data)
    assert body["tools"] == [{"google_search": {}}]
    assert "Freddi Mercury" in body["contents"][0]["parts"][0]["text"]
    assert "composers" in body["contents"][0]["parts"][0]["text"]   # istruzione: niente autori


def test_preferred_alias_and_fallback_without_web():
    f = Fake(models=("models/gemini-flash-latest", "models/gemini-3.6-flash"), fail_web=True,
             text=json.dumps({"title": "Like a Prayer", "artist": "Josh Fawaz",
                              "original_title": "Like a Prayer", "original_artist": "Madonna",
                              "note": "Remix di un brano noto."}))
    res = gemini.Client("k", fetch=f).correct("Like a Prayer (Afro House)", "Josh Fawaz")
    assert f.reqs[1].full_url.endswith("gemini-flash-latest:generateContent")
    assert "tools" not in json.loads(f.reqs[-1].data)          # riprovato senza ricerca web
    assert (res["original_title"], res["original_artist"]) == ("Like a Prayer", "Madonna")
    assert res["sources"] == [("discogs.com", "https://example.org/a"),
                              ("wikipedia.org", "https://example.org/b")]


def test_empty_fields_keep_original():
    f = Fake(answer={"title": "", "artist": "", "original_title": "", "original_artist": "",
                     "note": "Non riconosciuto."})
    res = gemini.Client("k", fetch=f, model="m").correct("Brano ignoto", "Nessuno")
    assert (res["title"], res["artist"]) == ("Brano ignoto", "Nessuno")


@pytest.mark.parametrize("code, words", [(403, "chiave"), (429, "limite"), (500, "500")])
def test_errors(code, words):
    with pytest.raises(gemini.GeminiError) as e:
        gemini.Client("k", fetch=Fake(fail=code), model="m").correct("a", "b")
    assert words in str(e.value)


def test_unreadable_answer():
    with pytest.raises(gemini.GeminiError):
        gemini.Client("k", fetch=Fake(text="non so"), model="m").correct("a", "b")


class Quota:
    """Google con limiti: «limit: 0» per un modello (solo a pagamento), e una volta il limite
    al minuto con «retryDelay»."""

    def __init__(self, paid=("gemini-3.5-flash-lite",), per_minute_once=False):
        self.paid, self.per_minute_once = set(paid), per_minute_once
        self.reqs, self.hit = [], False

    def __call__(self, req):
        self.reqs.append(req)
        if req.full_url.endswith("pageSize=200"):
            return _resp({"models": [{"name": "models/" + m, "supportedGenerationMethods": ["generateContent"]}
                                     for m in ("gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-flash-latest")]})
        model = req.full_url.split("/models/")[1].split(":")[0]
        if model in self.paid or (self.per_minute_once and not self.hit):
            self.hit = True
            details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}] \
                if model not in self.paid else []
            body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": details,
                                         "message": "You exceeded your current quota, please check your plan"
                                                    " and billing details. limit: 0"}}).encode()
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(body))
        return _resp({"candidates": [{"content": {"parts": [{"text": json.dumps(ANSWER)}]}}]})


def test_quota_passa_al_modello_successivo():
    f = Quota(paid=("gemini-3.5-flash-lite",))
    c = gemini.Client("k", fetch=f)
    c.sleep = lambda s: None
    res = c.correct("Living on my own", "Freddi Mercury")
    assert res["artist"] == "Freddie Mercury" and c.model == "gemini-flash-latest"
    tried = [r.full_url.split("/models/")[1].split(":")[0] for r in f.reqs if r.data]
    assert tried == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-latest"]


def test_limite_al_minuto_aspetta_e_riprova():
    f = Quota(paid=(), per_minute_once=True)
    c = gemini.Client("k", fetch=f)
    waits = []
    c.sleep = waits.append
    c.correct("Living on my own", "Freddi Mercury")
    assert waits == [8.0] and c.model == "gemini-3.5-flash-lite"


def test_prova_gemini_fa_una_richiesta_vera():
    f = Quota(paid=("gemini-3.5-flash-lite",))
    c = gemini.Client("k", fetch=f)
    c.sleep = lambda s: None
    assert c.check() == "gemini-flash-latest"
    with pytest.raises(gemini.GeminiError) as e:
        c2 = gemini.Client("k", fetch=Quota(paid=("gemini-3.6-flash", "gemini-3.5-flash-lite",
                                                  "gemini-flash-latest")))
        c2.sleep = lambda s: None
        c2.check()
    assert "limite" in str(e.value) and "limit: 0" in str(e.value)


class Registro:
    """Come nel registro dell'utente: i 2.5 rispondono 404 «non più disponibile», la ricerca web
    risponde 429 «quota esaurita», senza ricerca web invece funziona."""

    def __init__(self):
        self.reqs = []

    def __call__(self, req):
        self.reqs.append(req)
        if req.full_url.endswith("pageSize=200"):
            return _resp({"models": [{"name": "models/" + m, "supportedGenerationMethods": ["generateContent"]}
                                     for m in ("gemini-2.5-flash", "gemini-flash-latest")]})
        model = req.full_url.split("/models/")[1].split(":")[0]
        if model == "gemini-2.5-flash":
            body = json.dumps({"error": {"code": 404, "status": "NOT_FOUND", "message":
                                         "This model models/gemini-2.5-flash is no longer available "
                                         "to new users."}}).encode()
            raise urllib.error.HTTPError(req.full_url, 404, "x", {}, io.BytesIO(body))
        if "tools" in json.loads(req.data):
            body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                         "message": "You exceeded your current quota"}}).encode()
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(body))
        return _resp({"candidates": [{"content": {"parts": [{"text": json.dumps(ANSWER)}]}}]})

    def tried(self):
        out = [(r.full_url.split("/models/")[1].split(":")[0], "tools" in json.loads(r.data))
               for r in self.reqs if r.data]
        self.reqs = []
        return out


def test_modello_sparito_e_ricerca_web_esaurita():
    f = Registro()
    c = gemini.Client("k", fetch=f)
    c.model = "gemini-2.5-flash"                                     # quello usato l'ultima volta
    c.sleep = lambda s: None
    assert c.correct("Living on my own", "Freddi Mercury")["artist"] == "Freddie Mercury"
    assert f.tried() == [("gemini-2.5-flash", True),                # 404: niente «senza web»
                         ("gemini-flash-latest", True), ("gemini-flash-latest", False)]
    assert "gemini-2.5-flash" in c.gone and c.no_web
    c.correct("Get Lucky", "Daft Punk")                              # brano dopo: subito senza web
    assert f.tried() == [("gemini-flash-latest", False)]
    c.no_web = False                                                 # nuova ricerca
    c.correct("Get Lucky", "Daft Punk")
    assert f.tried() == [("gemini-flash-latest", True), ("gemini-flash-latest", False)]
