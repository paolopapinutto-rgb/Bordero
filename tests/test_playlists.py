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
           f"{(tmp_path / 'b.flac').as_uri()}\n../b.flac\n")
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


NML = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="19"><HEAD COMPANY="www.native-instruments.com" PROGRAM="Traktor"></HEAD>
<COLLECTION ENTRIES="4">
<ENTRY TITLE="Show Me Love" ARTIST="Robin S"><LOCATION DIR="/:Musica/:" FILE="robin.mp3" VOLUME="Z:"></LOCATION>
<INFO PLAYTIME="256" PLAYTIME_FLOAT="256.300"></INFO><EXTENDEDDATA EXTENDEDTYPE="HistoryData" PLAYEDPUBLIC="1"></EXTENDEDDATA></ENTRY>
<ENTRY TITLE="Get Lucky" ARTIST="Daft Punk"><LOCATION DIR="/:Musica/:" FILE="lucky.mp3" VOLUME="Z:"></LOCATION>
<INFO PLAYTIME="248"></INFO><EXTENDEDDATA EXTENDEDTYPE="HistoryData" PLAYEDPUBLIC="1"></EXTENDEDDATA></ENTRY>
<ENTRY TITLE="Solo in cuffia" ARTIST="Nessuno"><LOCATION DIR="/:Musica/:" FILE="cuffia.mp3" VOLUME="Z:"></LOCATION>
<EXTENDEDDATA EXTENDEDTYPE="HistoryData" PLAYEDPUBLIC="0"></EXTENDEDDATA></ENTRY>
<ENTRY ARTIST=""><LOCATION DIR="/:Musica/:" FILE="Faithless - We Come 1.wav" VOLUME="Z:"></LOCATION></ENTRY>
</COLLECTION><SETS ENTRIES="0"></SETS>
<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1"><NODE TYPE="PLAYLIST" NAME="HistoryPlaylist">
<PLAYLIST ENTRIES="5" TYPE="LIST">
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="Z:/:Musica/:lucky.mp3"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="Z:/:Musica/:cuffia.mp3"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="Z:/:Musica/:robin.mp3"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="Z:/:Musica/:lucky.mp3"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="Z:/:Musica/:Faithless - We Come 1.wav"></PRIMARYKEY></ENTRY>
</PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS></NML>
"""


def test_cronologia_traktor(tmp_path):
    p = _w(tmp_path / "history_2026y12m28d_23h14m02s.nml", NML)
    rows = playlists.read_list(p)
    assert [(r.title, r.artist) for r in rows] == [               # ordine della serata,
        ("Get Lucky", "Daft Punk"), ("Show Me Love", "Robin S"),  # senza la cuffia e
        ("We Come 1", "Faithless")]                               # senza doppioni
    assert rows[1].duration == 256.3


def test_traktor_file_presente(tmp_path):
    """Il file c'è su questo computer: Windows (VOLUME «C:») o Mac (il disco principale)."""
    music = tmp_path / "Musica"
    music.mkdir()
    (music / "lucky.mp3").write_bytes(b"x")
    vol = music.drive if os.name == "nt" else "Macintosh HD"
    dir_ = "".join("/:" + p for p in music.parts[1:]) + "/:"
    nml = NML.replace('VOLUME="Z:"', f'VOLUME="{vol}"').replace('DIR="/:Musica/:"', f'DIR="{dir_}"')
    nml = nml.replace("Z:/:Musica/:", vol + dir_)
    out = playlists.read_list(_w(tmp_path / "h.nml", nml))
    assert out[0] == os.path.normpath(str(music / "lucky.mp3")) and out[1].title == "Show Me Love"


def test_nml_rotto(tmp_path):
    with pytest.raises(CsvError):
        playlists.read_list(_w(tmp_path / "x.nml", "<NML><COLLECTION>"))
    with pytest.raises(CsvError):
        playlists.read_list(_w(tmp_path / "y.nml", "<ALTRO/>"))


def test_rekordbox_txt_utf16(tmp_path):
    p = tmp_path / "serata.txt"
    p.write_bytes(("#\tArtwork\tTrack Title\tArtist\tAlbum\tGenre\tBPM\tRating\tTime\tKey\tDate Added\n"
                   "1\t\tGet Lucky\tDaft Punk\tRAM\tDisco\t116.00\t\t04:08\t6A\t2026-12-01\n"
                   "2\t\tDésenchantée\tMylène Farmer\t\tPop\t118.00\t\t05:18\t1A\t2026-12-01\n"
                   ).encode("utf-16"))
    rows = playlists.read_list(str(p))
    assert [(r.title, r.artist) for r in rows] == [("Get Lucky", "Daft Punk"),
                                                    ("Désenchantée", "Mylène Farmer")]


RB = """<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><PRODUCT Name="rekordbox" Version="7.0.0"/>
<COLLECTION Entries="3">
<TRACK TrackID="1" Name="Get Lucky" Artist="Daft Punk" TotalTime="248" Location="file://localhost/Z:/Musica/lucky.mp3"/>
<TRACK TrackID="2" Name="Show Me Love" Artist="Robin S" TotalTime="256" Location="file://localhost/Z:/Musica/robin.mp3"/>
<TRACK TrackID="3" Name="" Artist="" Location="file://localhost/Z:/Musica/Faithless%20-%20We%20Come%201.wav"/>
</COLLECTION>
<PLAYLISTS><NODE Type="0" Name="ROOT" Count="2">
<NODE Name="Sabato" Type="1" KeyType="0" Entries="2"><TRACK Key="2"/><TRACK Key="1"/></NODE>
<NODE Type="0" Name="Cartella" Count="1"><NODE Name="Vuota" Type="1" Entries="0"/>
<NODE Name="Domenica" Type="1" Entries="2"><TRACK Key="3"/><TRACK Key="1"/></NODE></NODE>
</NODE></PLAYLISTS></DJ_PLAYLISTS>
"""


def test_rekordbox_xml(tmp_path):
    p = _w(tmp_path / "rekordbox.xml", RB)
    with pytest.raises(playlists.ChoosePlaylist) as e:
        playlists.read_list(p)
    assert e.value.names == [("Sabato", 2), ("Cartella / Domenica", 2)]
    assert playlists.rekordbox_playlists(p) == e.value.names
    rows = playlists.read_rekordbox(p, "Cartella / Domenica")
    assert [(r.title, r.artist) for r in rows] == [("We Come 1", "Faithless"), ("Get Lucky", "Daft Punk")]
    one = _w(tmp_path / "una.xml", RB.replace('<NODE Name="Domenica" Type="1" Entries="2"><TRACK Key="3"/><TRACK Key="1"/></NODE>', ""))
    assert [r.title for r in playlists.read_list(one)] == ["Show Me Love", "Get Lucky"]
    with pytest.raises(CsvError):
        playlists.read_rekordbox(p, "Non c'è")
    with pytest.raises(CsvError):
        playlists.read_list(_w(tmp_path / "altro.xml", "<rss/>"))


def test_rekordbox_file_presente(tmp_path):
    music = tmp_path / "Musica"
    music.mkdir()
    (music / "lucky.mp3").write_bytes(b"x")
    p = _w(tmp_path / "r.xml", RB.replace("file://localhost/Z:/Musica/lucky.mp3",
                                          (music / "lucky.mp3").as_uri()))
    assert playlists.read_rekordbox(p, "Sabato")[1] == os.path.normpath(str(music / "lucky.mp3"))
