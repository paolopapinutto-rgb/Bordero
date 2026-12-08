"""Gemini (Google), a richiesta: corregge titolo e artista di un brano scritti male (note da DJ,
errori di battitura, campi scambiati) e indica l'opera originale di remix e cover, così la
ricerca su MusicBrainz e Discogs trova il brano giusto. Per verificare cerca su internet con
Google e restituisce le pagine usate.

Gemini NON fornisce gli autori: quelli arrivano sempre da MusicBrainz o Discogs.
Serve una chiave gratuita di Google AI Studio (Altro → Impostazioni)."""
import json
import re
import urllib.error
import urllib.request

from .store import log

API = "https://generativelanguage.googleapis.com/v1beta"
KEY_PAGE = "https://aistudio.google.com/apikey"

PROMPT = """You help a DJ match tracks from a play history to music databases (MusicBrainz, Discogs).
Title and artist come from DJ software and may contain: DJ notes (grid, edit, custom, cut, short,
the name of whoever edited it), typos, title and artist swapped or merged, several artists
separated by ';', remix or version names, junk like **HQ Audio**.
Search the web (Google) to check the track, then return the official recording title and main
artist(s) as they appear on releases, with typos fixed.
If the track is a remix, edit, cover or re-recording of a known song, also give the original song
title and the original artist. Never invent: if you don't recognise the track, return title and
artist only cleaned of DJ notes, and leave the original fields empty. Do not give composers or any
other information. In "note" write one short sentence in Italian saying what you changed.
Answer with only this JSON object, nothing else:
{{"title": "...", "artist": "...", "original_title": "...", "original_artist": "...", "note": "..."}}

Title: {title}
Artist: {artist}"""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "artist": {"type": "STRING"},
        "original_title": {"type": "STRING"},
        "original_artist": {"type": "STRING"},
        "note": {"type": "STRING"},
    },
    "required": ["title", "artist", "original_title", "original_artist", "note"],
}

PREFERRED = "gemini-flash-latest"
_SKIP = ("lite", "image", "tts", "audio", "live", "embedding", "exp", "vision", "thinking")


class GeminiError(Exception):
    def __init__(self, msg, key_problem=False):
        super().__init__(msg)
        self.key_problem = key_problem


def _google_error(e):
    """(messaggio, stato) dall'errore JSON di Google, per esempio
    ("API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT")."""
    try:
        d = json.loads(e.read().decode("utf-8", "replace"))
        err = d.get("error", {}) if isinstance(d, dict) else {}
        reasons = " ".join(x.get("reason", "") for x in err.get("details", []) if isinstance(x, dict))
        return str(err.get("message", ""))[:300], f"{err.get('status', '')} {reasons}".strip()
    except Exception:  # noqa: BLE001
        return "", ""


def _default_fetch(req):
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


class Client:
    def __init__(self, key, fetch=None, model=None):
        self.key = key.strip()
        self.fetch = fetch or _default_fetch
        self.model = model

    def _call(self, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            API + path, data=data, method="POST" if data else "GET",
            headers={"x-goog-api-key": self.key, "Content-Type": "application/json"})
        try:
            return json.loads(self.fetch(req).decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg, status = _google_error(e)
            log(f"Gemini {e.code} su {path.split('?')[0]}: {status} {msg}")
            detail = f"\n\nRisposta di Google: {msg}" if msg else ""
            key_bad = "API_KEY" in status or "api key" in msg.lower() or \
                (e.code in (401, 403) and not msg) or "PERMISSION_DENIED" in status
            if key_bad:
                raise GeminiError("Gemini non accetta la chiave: controllala in Altro → "
                                  "Impostazioni con «Prova Gemini»." + detail, key_problem=True)
            if e.code == 429:
                raise GeminiError("Gemini: limite gratuito raggiunto per ora. Riprova più tardi "
                                  "(si azzera ogni giorno)." + detail)
            raise GeminiError(f"Gemini ha risposto con un errore ({e.code})." + detail)
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"Gemini non raggiungibile: {e}")
            raise GeminiError(f"Gemini non raggiungibile: controlla la connessione ({e}).")

    def check(self):
        """Per «Prova Gemini»: il modello che verrà usato (solleva GeminiError se la chiave
        non va)."""
        self.model = None
        return self.pick_model()

    def pick_model(self):
        """Il modello «flash» più recente tra quelli disponibili per la chiave (i nomi cambiano
        spesso: meglio chiedere a Google che scriverlo nel programma)."""
        if self.model:
            return self.model
        data = self._call("/models?pageSize=200")
        names = [m["name"].split("/", 1)[-1] for m in data.get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
        if PREFERRED in names:
            self.model = PREFERRED
        else:
            flash = [n for n in names if "flash" in n and not any(s in n for s in _SKIP)]
            if not flash:
                raise GeminiError("Nessun modello Gemini adatto disponibile per questa chiave.")

            def version(n):
                nums = [int(x) for x in n.replace("-", ".").split(".") if x.isdigit()]
                return (("preview" not in n), nums)
            self.model = max(flash, key=version)
        return self.model

    def correct(self, title, artist, web=True):
        """{"title", "artist", "original_title", "original_artist", "note", "sources"}: nomi
        corretti e pagine web consultate [(titolo, indirizzo)]. Con web=True Gemini cerca su
        internet con Google; se il modello non lo permette si riprova senza."""
        prompt = PROMPT.format(title=title, artist=artist)
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0}}
        if web:
            body["tools"] = [{"google_search": {}}]
        else:
            body["generationConfig"].update(responseMimeType="application/json", responseSchema=SCHEMA)
        try:
            data = self._call(f"/models/{self.pick_model()}:generateContent", body)
        except GeminiError as e:
            # la ricerca web può non essere ammessa per quel modello o quella chiave: si
            # riprova senza (ma non se il problema è la chiave o il limite raggiunto)
            if web and not e.key_problem and "limite" not in str(e):
                log("Gemini: riprovo senza ricerca web")
                return self.correct(title, artist, web=False)
            raise
        try:
            if not data.get("candidates"):
                why = (data.get("promptFeedback") or {}).get("blockReason", "")
                log(f"Gemini: nessuna risposta {why} {str(data)[:300]}")
                raise GeminiError("Gemini non ha dato una risposta" + (f" ({why})." if why else "."))
            cand = data["candidates"][0]
            text = "".join(p.get("text", "") for p in cand["content"]["parts"])
            m = re.search(r"\{.*\}", text, re.S)
            res = json.loads(m.group(0) if m else text)
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            log(f"Gemini: risposta non capita: {str(data)[:500]}")
            raise GeminiError("Gemini ha dato una risposta che non capisco. Riprova.")
        out = {k: " ".join(str(res.get(k, "") or "").split()) for k in SCHEMA["properties"]}
        out["title"] = out["title"] or title
        out["artist"] = out["artist"] or artist
        sources = []
        for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) or []:
            w = ch.get("web") or {}
            if w.get("uri") and (w.get("title"), w["uri"]) not in sources:
                sources.append((w.get("title") or w["uri"], w["uri"]))
        out["sources"] = sources[:5]
        return out
