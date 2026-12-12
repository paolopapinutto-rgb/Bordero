"""Gemini (Google), a richiesta: corregge titolo e artista di un brano scritti male (note da DJ,
errori di battitura, campi scambiati) e indica l'opera originale di remix e cover, così la
ricerca su MusicBrainz e Discogs trova il brano giusto. Per verificare cerca su internet con
Google e restituisce le pagine usate.

Gemini NON fornisce gli autori: quelli arrivano sempre da MusicBrainz o Discogs.
Serve una chiave gratuita di Google AI Studio (Altro → Impostazioni Token)."""
import json
import re
import time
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

# prima i modelli del piano gratuito; i più nuovi spesso sono solo a pagamento (Google risponde
# subito «quota esaurita»). I 2.5 non sono più disponibili per le chiavi nuove (Google indica il
# 3.5 flash-lite); un modello che risponde «non esiste» viene saltato per tutta la sessione.
PREFERRED = ("gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest",
             "gemini-2.0-flash")
_SKIP = ("lite", "image", "tts", "audio", "live", "embedding", "exp", "vision", "thinking")


class GeminiError(Exception):
    def __init__(self, msg, key_problem=False, quota=False, retry=0.0, code=0):
        super().__init__(msg)
        self.code = code              # codice HTTP (404: modello che non esiste più)
        self.key_problem = key_problem
        self.quota = quota            # 429: limite del modello (al minuto o al giorno)
        self.retry = retry            # secondi da aspettare, se Google lo dice


def _google_error(e):
    """(messaggio, stato, secondi di attesa) dall'errore JSON di Google, per esempio
    ("API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT", 0)."""
    try:
        d = json.loads(e.read().decode("utf-8", "replace"))
        err = d.get("error", {}) if isinstance(d, dict) else {}
        details = [x for x in err.get("details", []) if isinstance(x, dict)]
        reasons = " ".join(x.get("reason", "") for x in details)
        retry = 0.0
        for x in details:
            m = re.match(r"^([\d.]+)s$", str(x.get("retryDelay", "")))
            if m:
                retry = float(m.group(1))
        return str(err.get("message", ""))[:400], f"{err.get('status', '')} {reasons}".strip(), retry
    except Exception:  # noqa: BLE001
        return "", "", 0.0


def _default_fetch(req):
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


class Client:
    def __init__(self, key, fetch=None, model=None):
        self.key = key.strip()
        self.fetch = fetch or _default_fetch
        self.model = model
        self.models = [model] if model else []
        self.sleep = time.sleep
        self.gone = set()             # modelli che rispondono «non esiste più»: non si riprovano
        self.no_web = False           # ricerca web esaurita: per questa ricerca si va senza

    def _call(self, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            API + path, data=data, method="POST" if data else "GET",
            headers={"x-goog-api-key": self.key, "Content-Type": "application/json"})
        try:
            return json.loads(self.fetch(req).decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg, status, retry = _google_error(e)
            log(f"Gemini {e.code} su {path.split('?')[0]}: {status} {msg[:160]}")
            detail = f"\n\nRisposta di Google: {msg}" if msg else ""
            key_bad = "API_KEY" in status or "api key" in msg.lower() or \
                (e.code in (401, 403) and not msg) or "PERMISSION_DENIED" in status
            if key_bad:
                raise GeminiError("Gemini non accetta la chiave: controllala in Altro → "
                                  "Impostazioni Token con «Prova Gemini»." + detail, key_problem=True)
            if e.code == 429:
                raise GeminiError("Gemini: limite gratuito raggiunto per ora, con tutti i modelli "
                                  "provati. Riprova più tardi (si azzera ogni giorno)." + detail,
                                  quota=True, retry=retry, code=429)
            raise GeminiError(f"Gemini ha risposto con un errore ({e.code})." + detail, code=e.code)
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"Gemini non raggiungibile: {e}")
            raise GeminiError(f"Gemini non raggiungibile: controlla la connessione ({e}).")

    def check(self):
        """Per «Prova Gemini»: una richiesta vera (breve), con lo stesso giro di modelli della
        ricerca. Restituisce il modello che ha risposto; solleva GeminiError se nessuno va."""
        self.model, self.models = None, []
        body = {"contents": [{"role": "user", "parts": [{"text": "Rispondi solo: ok"}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 5}}
        self._generate(body, web=False)
        return self.model

    def pick_models(self):
        """Modelli da provare, in ordine: prima quelli che nel piano gratuito hanno la ricerca
        Google, poi gli altri «flash» (i nomi cambiano spesso: si chiede a Google quali ci sono)."""
        if self.models:
            return self.models
        data = self._call("/models?pageSize=200")
        names = [m["name"].split("/", 1)[-1] for m in data.get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
        first = [n for n in PREFERRED if n in names]

        def version(n):
            nums = [int(x) for x in n.replace("-", ".").split(".") if x.isdigit()]
            return (("preview" not in n), nums)
        rest = sorted((n for n in names if "flash" in n and n not in first
                       and not any(x in n for x in _SKIP)), key=version, reverse=True)
        self.models = first + rest
        if not self.models:
            raise GeminiError("Nessun modello Gemini adatto disponibile per questa chiave.")
        return self.models

    def pick_model(self):
        return self.model or self.pick_models()[0]

    def _generate(self, body, web):
        """generateContent provando i modelli in ordine. Limite al minuto: si aspetta quanto
        dice Google (fino a un minuto) e si riprova; limite del modello: si passa al successivo.
        Con la ricerca web, se non è ammessa o è esaurita, si riprova senza."""
        last = None
        models = ([self.model] if self.model else []) + \
            [m for m in self.pick_models() if m != self.model]
        for model in [m for m in models if m not in self.gone]:
            variants = [True, False] if web and not self.no_web else [False]
            for use_web in variants:
                b = json.loads(json.dumps(body))
                if use_web:
                    b["tools"] = [{"google_search": {}}]
                elif web:
                    b["generationConfig"].update(responseMimeType="application/json",
                                                 responseSchema=SCHEMA)
                waited = False
                while True:
                    try:
                        data = self._call(f"/models/{model}:generateContent", b)
                        self.model = model
                        return data
                    except GeminiError as e:
                        if e.key_problem:
                            raise
                        last = e
                        if e.quota and e.retry and not waited and e.retry <= 60:
                            log(f"Gemini {model}: aspetto {e.retry:.0f} s (limite al minuto)")
                            self.sleep(e.retry + 1)
                            waited = True
                            continue
                        if e.code == 404:
                            self.gone.add(model)
                            if self.model == model:
                                self.model = None
                            log(f"Gemini {model}: non disponibile, non lo provo più")
                        elif use_web and e.quota:
                            self.no_web = True
                            log("Gemini: ricerca web esaurita, per questa ricerca continuo senza")
                        else:
                            log(f"Gemini {model}{' con ricerca web' if use_web else ''}: non va, "
                                f"provo {'senza ricerca web' if use_web else 'un altro modello'}")
                        break
                if model in self.gone:
                    break
        raise last or GeminiError("Gemini non ha risposto.")

    def correct(self, title, artist, web=True):
        """{"title", "artist", "original_title", "original_artist", "note", "sources"}: nomi
        corretti e pagine web consultate [(titolo, indirizzo)]. Con web=True Gemini cerca su
        internet con Google; se il modello non lo permette si riprova senza."""
        prompt = PROMPT.format(title=title, artist=artist)
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0}}
        data = self._generate(body, web)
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
