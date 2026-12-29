import os

import pytest

from bordero import playlists
from bordero.csvlist import CsvError


def _w(p, text, enc="utf-8"):
    p.write_bytes(text.encode(enc))
    return str(p)


def test_m3u_extinf_file_mancanti(tmp_path):
    p = _w(tmp_path / "serata.m3u8", "#EXTM3U\n"
           "#EXTINF:248,Daft Punk - Get Lucky\nD:\\Musica\\get lucky.mp3\n"
           "#EXTINF:-1,Solo titolo\n/non/esiste/solo.mp3\n"
           "/non/esiste/01 - Faithless - We Come 1.wav\n"
           "#EXTINF:248,Daft Punk - Get Lucky\nD:\\Musica\\get lucky (copia).mp3\n")
    rows = playlists.read_list(p)
    assert [(r.title, r.artist) for r in rows] == [
        ("Get Lucky", "Daft Punk"), ("Solo titolo", ""), ("We Come 1", "Faithless")]
    assert rows[0].duration == 248 and rows[0].path.startswith("csv:")


def test_m3u_file_presenti(tmp_path):
    music = tmp_path / "musica"
    music.mkdir()
    (music / "a.mp3").write_bytes(b"x")
    (tmp_path / "b.flac").write_bytes(b"x")
    p = _w(music / "lista.m3u", "#EXTM3U\n#EXTINF:1,X - Y\na.mp3\n"
           f"file://{(tmp_path / 'b.flac').as_posix()}\n../b.flac\n")
    out = playlists.read_list(p)
    assert out == [os.path.normpath(str(music / "a.mp3")), os.path.normpath(str(tmp_path / "b.flac"))]


def test_cronologia_virtualdj(tmp_path):
    p = _w(tmp_path / "2026-12-28.m3u", "#EXTVDJ:<time>23:14</time><lastplaytime>1767046440"
           "</lastplaytime><filesize>9133954</filesize><artist>Robin S</artist><title>Show Me"
           " Love</title><remix>Stonebridge Remix</remix><songlength>256.3</songlength>\n"
           "C:\\Musica\\Robin S - Show Me Love.mp3\n"
           "#EXTVDJ:<time>23:18</time><artist>Ce Ce Peniston &amp; Co</artist><title>Finally"
           "</title>\nC:\\Musica\\finally.mp3\n", enc="cp1252")
    rows = playlists.read_list(p)
    assert [(r.title, r.artist) for r in rows] == [
        ("Show Me Love (Stonebridge Remix)", "Robin S"), ("Finally", "Ce Ce Peniston & Co")]
    assert rows[0].duration == 256.3


def test_m3u_utf16_e_vuota(tmp_path):
    p = tmp_path / "u.m3u"
    p.write_bytes("#EXTM3U\n#EXTINF:1,Mylène Farmer - Désenchantée\nx.mp3\n".encode("utf-16"))
    assert playlists.read_list(str(p))[0].artist == "Mylène Farmer"
    with pytest.raises(CsvError):
        playlists.read_list(_w(tmp_path / "vuota.m3u", "#EXTM3U\n"))


def test_csv_come_prima(tmp_path):
    p = _w(tmp_path / "s.csv", "#;Title;Artist\n1;Get Lucky;Daft Punk\n")
    assert [(r.title, r.artist) for r in playlists.read_list(p)] == [("Get Lucky", "Daft Punk")]
