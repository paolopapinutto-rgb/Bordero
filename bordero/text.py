"""Testi: pulizia dei titoli, confronto tra nomi, titolo e artista dal nome del file."""
import os
import re
import unicodedata
from difflib import SequenceMatcher

# parti del titolo che indicano la versione e non l'opera (si tolgono per cercare)
_VERSION = re.compile(
    r"\s*[\(\[][^\)\]]*\b(mix|remix|edit|version|versione|remaster(ed)?|live|radio|club|"
    r"extended|original|instrumental|strumentale|acoustic|dub|vip|bootleg|rework|re-?edit|"
    r"mono|stereo|demo|feat\.?|ft\.?|featuring|with|mash-?up|v(?=\.))\b[^\)\]]*[\)\]]",
    re.I)
_DASH_VERSION = re.compile(
    r"\s+-\s+.*\b(mix|remix|edit|version|remaster(ed)?|live|radio|extended|original|"
    r"instrumental|acoustic)\b.*$", re.I)
# note da DJ in coda al titolo, fuori dalle parentesi: «Africa grid&short Logic»,
# «Dont Cry Tonight Edit DjScoot», «Rock me Amadeus custom» (prima ci dev'essere un titolo)
_DJ_TAIL = re.compile(
    r"(?<=\S)\s+(grid|re-?edit|edit|rework|custom|bootleg|mash-?up|extended|intro|outro)"
    r"(?![\w'])(?:\s*&\s*\w+)?.*$", re.I)
# «The Wall 1&2 Parte»
_PARTS = re.compile(r"(?<=\S)\s+\d+\s*(?:&|e|\+|-)\s*\d+\s*(?:parte|parti|part|parts|pt\.?)?\s*$", re.I)
_FEAT = re.compile(r"\s+(feat\.?|ft\.?|featuring|with|vs\.?|x)\s+.*$", re.I)
_TRACKNO = re.compile(r"^\s*(\d{1,3}|[A-D]\d{1,2})\s*[-_. )]+\s*")


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def clean_title(title):
    """Titolo dell'opera, senza «(Original Mix)», «feat. …», «- Remastered 2011» e le note
    da DJ come «grid & break Maxim», «Edit DjScoot», «1&2 Parte»."""
    t = re.sub(r"\*\*[^*]*\*\*", "", title or "")       # «**HQ Audio**»
    t = _VERSION.sub("", t)
    t = _DASH_VERSION.sub("", t)
    t = _DJ_TAIL.sub("", t)
    t = _PARTS.sub("", t)
    t = re.sub(r"\s+(feat\.?|ft\.?|featuring)\s+.*$", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip() or (title or "").strip()


def looks_like_version(text):
    """«Horny (Mousse T's Extended Mix)», «**HQ Audio**»: pezzo di titolo, non un nome."""
    return bool(_VERSION.search(text or "")) or "**" in (text or "")


def main_artist(artist):
    """Primo artista: «A feat. B», «A & B», «A, B» → «A»."""
    a = _FEAT.sub("", artist or "")
    a = re.split(r"\s*(?:,|&|;|/| and | e )\s*", a)[0]
    return a.strip()


def norm(s):
    """Per confrontare: minuscole, senza accenti, segni e articoli iniziali."""
    s = strip_accents((s or "").lower())
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"^(the|il|lo|la|i|gli|le|un|una) ", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def similarity(a, b):
    """0–1: quanto si somigliano due testi (titoli o nomi)."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    r = SequenceMatcher(None, a, b).ratio()
    # un testo contenuto nell'altro («Get Lucky» in «Get Lucky Radio Edit»)
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        r = max(r, 0.9)
    return r


def from_filename(path):
    """(artista, titolo) dal nome del file: «01 - Artista - Titolo.mp3»."""
    name = os.path.splitext(os.path.basename(path))[0]
    name = _TRACKNO.sub("", name).replace("_", " ")
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", name) if p.strip()]
    if len(parts) >= 2:
        return parts[0], " - ".join(parts[1:])
    return "", name.strip()


def join_names(names):
    """Elenco di nomi senza doppioni, nell'ordine: «A, B»."""
    out, seen = [], set()
    for n in names or []:
        n = (n or "").strip()
        k = norm(n)
        if n and k not in seen:
            seen.add(k)
            out.append(n)
    return ", ".join(out)


def split_names(text):
    """«A, B; C» → ["A", "B", "C"]."""
    return [p.strip() for p in re.split(r"\s*[,;/]\s*", text or "") if p.strip()]


def fmt_duration(sec):
    if not sec or sec <= 0:
        return ""
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


# parole che spesso i programmi DJ aggiungono ai titoli e che con la canzone non c'entrano
DEFAULT_FILTER_WORDS = ["edit", "re-edit", "beatgrid", "grid", "custom", "bootleg", "rework",
                        "HQ Audio", "Suona Meglio"]


_JUNK_PARENS = re.compile(
    r"[\(\[][^\)\]]*(\d+\s*_?k(?:bit|bps|b/s)|\b(?:aac|mp3|flac|wav|m4a|hq|official video|"
    r"video ufficiale|lyrics?|audio)\b)[^\)\]]*[\)\]]", re.I)


def filter_title(title, words=(), versions=True):
    """Titolo per la lista salvata: senza le parole del filtro («edit», «beatgrid»…) e, con
    versions=True, anche senza versioni e note da DJ («(Extended Mix)», «grid & break Maxim»,
    «feat. …»). Se non resta niente, il titolo torna com'era."""
    t = clean_title(title) if versions else (title or "")
    if versions:   # «(128kbit_AAC)», «[320 kbps]», «(Official Video)»
        t = _JUNK_PARENS.sub(" ", t)
    for w in sorted((w.strip() for w in words if w and w.strip()), key=len, reverse=True):
        pat = re.compile(r"(?<![\w'])" + re.escape(w) + r"(?![\w'])", re.I)
        # mai la prima parola del titolo: «Edit Me Now» resta com'è
        t = pat.sub(lambda m: " " if re.search(r"\w", t[:m.start()]) else m.group(0), t)
    t = re.sub(r"\*{2,}", " ", t)                            # «**» rimasti
    t = re.sub(r"[\(\[]\s*[\)\]]", " ", t)                  # parentesi rimaste vuote
    t = re.sub(r"\s*[&+_]\s*(?=[&+_\s]|$)", " ", t)         # «&» rimasti soli
    t = re.sub(r"\s+", " ", t).strip(" -–—_&+,;:/.")
    return t or (title or "").strip()
