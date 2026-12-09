"""Certificati per le connessioni HTTPS.

L'app per Mac porta con sé un Python che cerca i certificati in una cartella che sul Mac di
solito non c'è: senza questo, tutte le richieste (Discogs, MusicBrainz, Genius, Gemini,
aggiornamenti) falliscono con CERTIFICATE_VERIFY_FAILED. Si usa l'elenco di certifi, incluso
nell'app."""
import os
import ssl


def use_bundled_certs():
    """Da chiamare all'avvio, prima di qualunque richiesta."""
    try:
        import certifi
        path = certifi.where()
    except Exception:  # noqa: BLE001
        return None
    if os.path.exists(path):
        os.environ.setdefault("SSL_CERT_FILE", path)
        return path
    return None


def check(url="https://api.github.com"):
    """Per la compilazione (bordero --check-ssl): 0 se una richiesta HTTPS funziona,
    2 se mancano i certificati, 3 se la richiesta fallisce."""
    import urllib.request
    use_bundled_certs()
    n = ssl.create_default_context().cert_store_stats().get("x509_ca", 0)
    print("certificati:", n, os.environ.get("SSL_CERT_FILE", ""))
    if not n:
        return 2
    import urllib.error
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Bordero-check"})
        with urllib.request.urlopen(req, timeout=20) as r:
            print("HTTPS ok:", r.status)
        return 0
    except urllib.error.HTTPError as e:
        # il server ha risposto (anche con un errore, es. 403 «rate limit»): il collegamento
        # sicuro e i certificati funzionano
        print("HTTPS ok (il server ha risposto", e.code, ")")
        return 0
    except Exception as e:  # noqa: BLE001
        print("HTTPS non riuscito:", e)
        return 3
