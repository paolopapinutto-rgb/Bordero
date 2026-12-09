"""Lettura dei tag dai file veri (serve mutagen; MP3/FLAC/M4A anche ffmpeg)."""
import os
import shutil
import subprocess
import sys
import wave

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
mutagen = pytest.importorskip("mutagen")
from bordero.store import row_from_tags  # noqa: E402
from bordero.tags import read_tags, scan  # noqa: E402


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def _wav(path, sec=2.0):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x00" * int(22050 * sec))
    return path


def test_wav_with_id3(tmp_path):
    from mutagen.id3 import TCOM, TEXT, TIT2, TPE1, UFID
    from mutagen.wave import WAVE
    p = _wav(tmp_path / "brano.wav")
    f = WAVE(str(p))
    f.add_tags()
    f.tags.add(TIT2(encoding=3, text="Nel blu, dipinto di blu"))
    f.tags.add(TPE1(encoding=3, text="Domenico Modugno"))
    f.tags.add(TCOM(encoding=3, text="Domenico Modugno"))
    f.tags.add(TEXT(encoding=3, text=["Franco Migliacci", "Domenico Modugno"]))
    f.tags.add(UFID(owner="http://musicbrainz.org", data=b"rec-volare"))
    f.save()
    before = open(p, "rb").read()
    info = read_tags(str(p))
    assert open(p, "rb").read() == before                    # file non toccato
    assert info["title"] == "Nel blu, dipinto di blu" and info["artist"] == "Domenico Modugno"
    assert info["composers"] == ["Domenico Modugno"]
    assert info["lyricists"] == ["Franco Migliacci", "Domenico Modugno"]
    assert info["mb_recording"] == "rec-volare" and abs(info["duration"] - 2.0) < 0.05
    r = row_from_tags(info)
    assert r.source == "tag" and r.level == "verde"


def test_untagged_file_uses_filename(tmp_path):
    p = _wav(tmp_path / "03 - Daft Punk - Get Lucky (Radio Edit).wav")
    info = read_tags(str(p))
    assert info["artist"] == "Daft Punk" and info["title"] == "Get Lucky (Radio Edit)"
    r = row_from_tags(info)
    assert r.level == "rosso" and "nome del file" in r.note


def test_broken_file_does_not_crash(tmp_path):
    p = tmp_path / "rotto.mp3"
    p.write_bytes(b"\x00garbage" * 50)
    info = read_tags(str(p))
    assert info["title"] == "rotto"                          # almeno il nome del file


def test_scan_subfolders(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    for n in ("a/1.mp3", "a/b/2.FLAC", "a/note.txt", "a/.nascosto.mp3", "3.wav"):
        (tmp_path / n).write_bytes(b"x")
    found = [os.path.relpath(p, tmp_path).replace("\\", "/") for p in scan([str(tmp_path)])]
    assert found == ["3.wav", "a/1.mp3", "a/b/2.FLAC"]
    assert [os.path.basename(p) for p in scan([str(tmp_path)], recursive=False)] == ["3.wav"]
    assert len(scan([str(tmp_path), str(tmp_path / "a")])) == 3       # niente doppioni


@pytest.mark.parametrize("ext,args", [(".mp3", ["-c:a", "libmp3lame", "-id3v2_version", "3"]),
                                      (".flac", ["-c:a", "flac"]), (".m4a", ["-c:a", "aac"])])
def test_formats_via_ffmpeg(tmp_path, ext, args):
    ff = _ffmpeg()
    if not ff:
        pytest.skip("serve ffmpeg")
    src = _wav(tmp_path / "src.wav")
    out = tmp_path / ("brano" + ext)
    meta = ["-metadata", "title=Get Lucky", "-metadata", "artist=Daft Punk",
            "-metadata", "composer=Thomas Bangalter/Nile Rodgers"]
    subprocess.run([ff, "-v", "error", "-y", "-i", str(src), *args, *meta, str(out)], check=True)
    info = read_tags(str(out))
    assert info["title"] == "Get Lucky" and info["artist"] == "Daft Punk", info
    assert info["composers"] in (["Thomas Bangalter", "Nile Rodgers"],
                                 ["Thomas Bangalter/Nile Rodgers"]), info
    assert abs(info["duration"] - 2.0) < 0.2
