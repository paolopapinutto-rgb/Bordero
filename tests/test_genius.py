"""Genius con risposte finte."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from fake_genius import FakeFetch  # noqa: E402

from bordero import genius  # noqa: E402


def client():
    return genius.Client("tok", None, fetch=FakeFetch(), interval=0)


def test_autori_e_sempre_giallo():
    c = client()
    res = genius.lookup(c, "Two heads are bitter than one", "Cube")
    assert res["composers"] == ["Ginko", "Naxos"] and res["lyricists"] == []
    assert res["confidence"] <= genius.MAX_CONFIDENCE and "musica e testo non distinti" in res["note"]
    assert res["genius_url"] == "https://genius.com/Cube-two-heads"
    assert c.headers()["Authorization"] == "Bearer tok"


def test_ruoli_distinti():
    res = genius.lookup(client(), "Sola", "Nessuno")
    assert res["composers"] == ["Mario Rossi"] and res["lyricists"] == ["Anna Neri"]


def test_altro_artista_e_senza_autori():
    c = client()
    assert genius.lookup(c, "Two Heads Are Better Than One", "Altro Gruppo")["note"] == \
        "non trovato su Genius"
    res = genius.lookup(c, "Vuoto", "Qualcuno")
    assert not res["composers"] and "senza autori" in res["note"]


def test_senza_token():
    res = genius.lookup(genius.Client("", None, fetch=FakeFetch()), "Sola", "Nessuno")
    assert "manca il token" in res["note"]
