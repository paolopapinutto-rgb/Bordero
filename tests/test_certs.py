"""Certificati HTTPS: l'app usa quelli di certifi (sul Mac indispensabile)."""
import os
import ssl

import pytest

from bordero import certs


def test_usa_i_certificati_di_certifi(monkeypatch):
    certifi = pytest.importorskip("certifi")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    path = certs.use_bundled_certs()
    assert path == certifi.where() and os.environ["SSL_CERT_FILE"] == path
    assert ssl.create_default_context().cert_store_stats()["x509_ca"] > 0


def test_non_sovrascrive_una_scelta_esistente(monkeypatch, tmp_path):
    pytest.importorskip("certifi")
    mine = tmp_path / "miei.pem"
    mine.write_text("")
    monkeypatch.setenv("SSL_CERT_FILE", str(mine))
    certs.use_bundled_certs()
    assert os.environ["SSL_CERT_FILE"] == str(mine)
