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
    def __init__(self, models=("models/gemini-2.5-flash", "models/gemini-3.6-flash",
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
    assert c.model == "gemini-3.6-flash"                      # il «flash» più recente, non «lite»
    assert gen.full_url.endswith("/models/gemini-3.6-flash:generateContent")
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
