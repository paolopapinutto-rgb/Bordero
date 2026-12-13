"""Copertine: ricerca (risposte finte) e scrittura nei tag solo dove mancano."""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from bordero import covers, discogs, musicbrainz  # noqa: E402
from bordero.store import Row  # noqa: E402
from fake_dg import FakeFetch as DgFetch  # noqa: E402
from fake_mb import FakeFetch  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + bytes(range(256)) * 4
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 300


def test_find_cover_prefers_official_release():
    asked = []

    def fetch(url, headers=None):
        asked.append(url)
        return JPEG if "rel-ram" in url else None
    c = musicbrainz.Client(None, fetch=FakeFetch(), interval=0)
    data, src = covers.find_cover(Row(path="x.mp3", mb_recording="rec-lucky"), c, None, fetch)
    assert data == JPEG and src == "Cover Art Archive"
    assert asked[0].endswith("/rel-ram/front-500")          # prima l'uscita ufficiale


def test_find_cover_from_discogs_with_token():
    got = {}

    def fetch(url, headers=None):
        got["url"], got["h"] = url, headers
        return JPEG
    dg = discogs.Client("tok", None, fetch=DgFetch(), interval=0)
    data, src = covers.find_cover(Row(path="x.mp3", discogs_release="101"), None, dg, fetch)
    assert src == "Discogs" and got["url"].endswith("101.jpg")
    assert got["h"]["Authorization"] == "Discogs token=tok"


def test_find_cover_needs_recognised_track():
    data, why = covers.find_cover(Row(path="x.mp3"), None, None, lambda *a: JPEG)
    assert data is None and "riconosciuto" in why


def test_write_cover_wav_only_once(tmp_path):
    pytest.importorskip("mutagen")
    from test_tags import _wav
    p = str(_wav(tmp_path / "a.wav"))
    assert covers.write_cover(p, JPEG) is True
    assert covers.has_cover(p)
    before = open(p, "rb").read()
    assert covers.write_cover(p, PNG) is False              # c'è già: non si tocca
    assert open(p, "rb").read() == before
    from mutagen.wave import WAVE
    assert WAVE(p).tags.getall("APIC")[0].data == JPEG


@pytest.mark.parametrize("ext,args,ok", [(".mp3", ["-c:a", "libmp3lame"], True),
                                         (".aiff", ["-c:a", "pcm_s16be"], True),
                                         (".flac", ["-c:a", "flac"], False),
                                         (".m4a", ["-c:a", "aac"], False)])
def test_write_cover_formats(tmp_path, ext, args, ok):
    """Copertine solo in MP3, WAV e AIFF: FLAC e M4A restano identici."""
    mutagen = pytest.importorskip("mutagen")
    from test_tags import _ffmpeg, _wav
    ff = _ffmpeg()
    if not ff:
        pytest.skip("serve ffmpeg")
    src = _wav(tmp_path / "s.wav")
    out = str(tmp_path / ("b" + ext))
    r = subprocess.run([ff, "-v", "error", "-y", "-i", str(src), *args, out], capture_output=True)
    if r.returncode != 0:
        pytest.skip("codifica non disponibile: " + ext)
    before = open(out, "rb").read()
    assert not covers.has_cover(out)
    assert covers.write_cover(out, JPEG) is ok
    if ok:
        assert covers.has_cover(out)
        assert covers.write_cover(out, JPEG) is False
        assert abs(mutagen.File(out).info.length - 2.0) < 0.2      # il suono è rimasto
    else:
        assert open(out, "rb").read() == before and not covers.has_cover(out)


def test_find_covers_piu_di_una():
    """Tutte le copertine: Cover Art Archive (uscite diverse) e Discogs, senza doppioni."""
    imgs = {"rel-ram": JPEG, "rel-single": JPEG + b"x"}

    def fetch(url, headers=None):
        for k, v in imgs.items():
            if k in url:
                return v
        return PNG if url.endswith(".jpg") else None
    c = musicbrainz.Client(None, fetch=FakeFetch(), interval=0)
    dg = discogs.Client("tok", None, fetch=DgFetch(), interval=0)
    found, why = covers.find_covers(Row(path="x.mp3", mb_recording="rec-lucky",
                                        discogs_release="101"), c, dg, fetch)
    datas = [f["data"] for f in found]
    assert found and not why and len(datas) == len(set(datas))
    assert found[0]["source"] == "Cover Art Archive" and found[-1]["source"] == "Discogs"
    assert covers.find_covers(Row(path="x.mp3"), None, None, fetch)[0] == []


def test_write_cover_sostituisce(tmp_path):
    pytest.importorskip("mutagen")
    from test_tags import _wav
    p = str(_wav(tmp_path / "a.wav"))
    assert covers.read_cover(p) is None
    assert covers.write_cover(p, JPEG) is True and covers.read_cover(p) == JPEG
    assert covers.write_cover(p, PNG) is False and covers.read_cover(p) == JPEG
    assert covers.write_cover(p, PNG, replace=True) is True and covers.read_cover(p) == PNG
    assert open(p, "rb").read().count(JPEG) == 0                     # la vecchia è tolta
