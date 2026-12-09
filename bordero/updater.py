"""Aggiornamento in un clic: controlla su GitHub se c'è una versione più nuova di Borderò e,
se lo chiedi, la scarica e la apre (Windows: l'installer; Mac: lo zip del tipo di Mac giusto).

Si guarda solo l'ultima release pubblicata: le pre-release di prova non vengono proposte."""
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import urllib.request

from . import __version__
from .store import log

REPO = "paolopapinutto-rgb/Bordero"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
USER_AGENT = f"Bordero/{__version__} (+https://github.com/{REPO})"


class UpdateError(Exception):
    pass


def parse_version(v):
    """«v0.3.1» → (0, 3, 1); le parti non numeriche vengono ignorate."""
    return tuple(int(x) for x in re.findall(r"\d+", (v or "").split("-")[0]))


def is_newer(remote, local=__version__):
    return parse_version(remote) > parse_version(local)


def asset_name(system=None, machine=None):
    """Il file della release giusto per questo computer (None: si apre la pagina)."""
    system = system or sys.platform
    machine = (machine or platform.machine() or "").lower()
    if system.startswith("win"):
        return "Bordero_Windows_Setup.exe"
    if system == "darwin":
        return "Bordero_Mac_AppleSilicon.zip" if machine in ("arm64", "aarch64") \
            else "Bordero_Mac_Intel.zip"
    return None


def _default_fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def check(fetch=None, local=__version__):
    """{"version", "notes", "url", "name", "page"} se c'è una versione più nuova, altrimenti None."""
    try:
        data = json.loads((fetch or _default_fetch)(LATEST).decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        log(f"Aggiornamenti: controllo non riuscito: {e}")
        raise UpdateError(f"Non riesco a controllare gli aggiornamenti ({e}).")
    tag = data.get("tag_name", "")
    if data.get("draft") or data.get("prerelease") or not is_newer(tag, local):
        return None
    name = asset_name()
    url = next((a.get("browser_download_url") for a in data.get("assets", [])
                if a.get("name") == name), None) if name else None
    return {"version": tag.lstrip("v"), "notes": data.get("body") or "", "url": url,
            "name": name, "page": data.get("html_url") or PAGE}


def download(url, name, progress=None, opener=None):
    """Scarica il file (Mac: in Download, così l'app estratta è lì; Windows: nella cartella
    temporanea). progress(scaricati, totale) viene chiamata durante lo scaricamento."""
    folder = os.path.join(os.path.expanduser("~"), "Downloads") if sys.platform == "darwin" \
        else os.path.join(tempfile.gettempdir(), "Bordero_aggiornamento")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, name)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r, open(dest + ".part", "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(dest + ".part", dest)
    except Exception as e:  # noqa: BLE001
        log(f"Aggiornamenti: scaricamento non riuscito: {e}")
        raise UpdateError(f"Scaricamento non riuscito ({e}).")
    return dest


def launch(path):
    """Windows: avvia l'installer (l'app poi si chiude); Mac: apre lo zip (si estrae
    Bordero.app in Download) e mostra la cartella nel Finder."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
        subprocess.Popen(["open", os.path.dirname(path)])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])
