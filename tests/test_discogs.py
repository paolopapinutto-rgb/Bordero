"""Autori da Discogs (risposte finte)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from bordero import discogs  # noqa: E402
from fake_dg import FakeFetch  # noqa: E402


def _client(token="abc"):
    f = FakeFetch()
    return discogs.Client(token, None, fetch=f, interval=0), f


def test_helpers():
    assert discogs._clean_name("Nile Rodgers (2)") == "Nile Rodgers"
    assert discogs._clean_name("Prince*") == "Prince"
    assert discogs._roles("Written-By [Uncredited], Producer") == {"written-by", "producer"}
    assert discogs._positions("A1, A3 to A5") == {"A1", "A3", "A4", "A5"}
    assert discogs._positions("") is None


def test_token_header():
    c, _ = _client("segreto")
    assert c.headers()["Authorization"] == "Discogs token=segreto"
    assert "Bordero/" in c.headers()["User-Agent"]


def test_lookup_track_and_release_credits():
    c, f = _client()
    res = discogs.lookup(c, "Notte Bianca (Club Mix)", "DJ Uno", 370)
    # la prima release non ha crediti: si passa alla seconda
    assert res["composers"] == ["Luca Verdi", "Anna Bianchi"]          # traccia + release (A1 to A2)
    assert res["lyricists"] == ["Sara Neri"]
    assert "Altro Autore" not in res["composers"]                       # vale solo per B1
    assert res["discogs_release"] == "101" and res["cover_url"].endswith("101.jpg")
    assert 0.5 < res["confidence"] <= 0.95


def test_no_token_no_requests():
    c, f = _client("")
    res = discogs.lookup(c, "Notte Bianca", "DJ Uno")
    assert res["composers"] == [] and "token" in res["note"] and f.urls == []


def test_not_found():
    c, _ = _client()
    res = discogs.lookup(c, "Brano che non esiste", "Nessuno")
    assert res["composers"] == [] and "non trovato" in res["note"]


def test_compilation_found_by_title_only():
    """«Ball and Chain» di Wax è in una compilation: l'artista del disco è «Various»."""
    c, f = _client()
    res = discogs.lookup(c, "Ball and Chain", "Wax", 516)
    assert res["composers"] == ["Mario Cera"]                 # non quello di Big Mama Thornton
    assert res["discogs_release"] == "201" and res["cover_url"].endswith("201.jpg")
    assert any("artist=Wax" in u for u in f.urls) and any("track=Ball" in u and "artist" not in u
                                                          for u in f.urls)


def test_same_title_other_artist_is_skipped():
    c, _ = _client()
    res = discogs.lookup(c, "Ball and Chain", "Janis Joplin", 300)
    assert res["composers"] == [] and res["discogs_release"] == ""


def test_token_rifiutato_messaggio_e_registro(tmp_path):
    """Token rifiutato: messaggio con il testo di Discogs, e la riga nel registro."""
    import os

    from fake_dg import RejectFetch
    from bordero.musicbrainz import NetworkError
    from bordero.store import log_path
    dg = discogs.Client("sbagliato", None, fetch=RejectFetch(), interval=0)
    with pytest.raises(NetworkError) as e:
        discogs.lookup(dg, "Notte Bianca", "DJ Uno")
    assert "token" in str(e.value) and "You must authenticate" in str(e.value)
    assert os.path.exists(log_path())
    assert "Discogs 401" in open(log_path(), encoding="utf-8").read()
