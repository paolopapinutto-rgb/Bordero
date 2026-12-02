"""Prova con il vero MusicBrainz (solo se c'è internet; si salta altrimenti)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bordero import musicbrainz  # noqa: E402


@pytest.mark.skipif(os.environ.get("BORDERO_LIVE") != "1", reason="solo con BORDERO_LIVE=1")
@pytest.mark.parametrize("title,artist,sec,expect", [
    ("Nel blu, dipinto di blu", "Domenico Modugno", 211, "Modugno"),
    ("Bohemian Rhapsody", "Queen", 355, "Mercury"),
    # 12" di Wax (Andrew Gold e Graham Gouldman): segnalato come non trovato
    ("Ball and Chain", "Wax", 516, "Gouldman"),
])
def test_real_musicbrainz(title, artist, sec, expect):
    c = musicbrainz.Client(None)
    try:
        cands = musicbrainz.search(c, title, artist, sec)
        for sc, r in cands[:5]:
            print(f"  candidato {sc:.2f}: {r.get('title')} – {musicbrainz._credit_name(r)} "
                  f"({(r.get('length') or 0) / 1000:.0f} s) {r['id']}")
        res = musicbrainz.lookup(c, title, artist, sec)
    except musicbrainz.NetworkError as e:
        pytest.skip(str(e))
    print(title, "→", res)
    names = " ".join(res["composers"] + res["lyricists"])
    assert expect in names, res
