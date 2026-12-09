"""Aggiornamento in un clic, con risposte finte di GitHub."""
import io
import json
import os

import pytest

from bordero import updater


def release(tag="v9.9", prerelease=False):
    names = ["Bordero_Windows_Setup.exe", "Bordero_Windows.zip", "Bordero_Mac_AppleSilicon.zip",
             "Bordero_Mac_Intel.zip", "Bordero_Istruzioni.pdf"]
    return {"tag_name": tag, "prerelease": prerelease, "draft": False, "body": "## Novità\n- tante",
            "html_url": f"https://github.com/x/y/releases/tag/{tag}",
            "assets": [{"name": n, "browser_download_url": "https://example.org/" + n} for n in names]}


def fetch_of(data):
    seen = []

    def fetch(url):
        seen.append(url)
        return json.dumps(data).encode()
    fetch.seen = seen
    return fetch


@pytest.mark.parametrize("remote, local, newer", [
    ("v0.4", "0.3.1", True), ("v0.10", "0.9", True), ("v0.3.1", "0.3.1", False),
    ("v0.3", "0.3.1", False), ("v1.0", "0.9.5", True)])
def test_versioni(remote, local, newer):
    assert updater.is_newer(remote, local) is newer


@pytest.mark.parametrize("system, machine, name", [
    ("win32", "AMD64", "Bordero_Windows_Setup.exe"),
    ("darwin", "arm64", "Bordero_Mac_AppleSilicon.zip"),
    ("darwin", "x86_64", "Bordero_Mac_Intel.zip"),
    ("linux", "x86_64", None)])
def test_file_giusto(system, machine, name):
    assert updater.asset_name(system, machine) == name


def test_controllo(monkeypatch):
    monkeypatch.setattr(updater, "asset_name", lambda *a: "Bordero_Mac_Intel.zip")
    f = fetch_of(release("v9.9"))
    info = updater.check(fetch=f, local="0.4")
    assert info["version"] == "9.9" and info["url"].endswith("Bordero_Mac_Intel.zip")
    assert f.seen == [updater.LATEST]                   # solo l'ultima release, non le prove
    assert updater.check(fetch=fetch_of(release("v0.4")), local="0.4") is None
    assert updater.check(fetch=fetch_of(release("v9.9", prerelease=True)), local="0.4") is None


def test_controllo_senza_rete():
    def broken(url):
        raise OSError("niente rete")
    with pytest.raises(updater.UpdateError):
        updater.check(fetch=broken)


class _Resp(io.BytesIO):
    headers = {"Content-Length": "6"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_scaricamento(tmp_path, monkeypatch):
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(updater.os.path, "expanduser", lambda p: str(tmp_path))
    got = []
    path = updater.download("https://example.org/f", "Bordero_Windows_Setup.exe",
                            progress=lambda d, t: got.append((d, t)),
                            opener=lambda req, timeout: _Resp(b"abcdef"))
    assert open(path, "rb").read() == b"abcdef" and got[-1] == (6, 6)
    assert not os.path.exists(path + ".part")
