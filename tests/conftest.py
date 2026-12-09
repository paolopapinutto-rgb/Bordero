import pytest


@pytest.fixture(autouse=True)
def _cartella_dati_di_prova(tmp_path, monkeypatch):
    """I test non scrivono mai nella cartella dei dati vera (memoria, cache, registro)."""
    monkeypatch.setenv("BORDERO_DATA_DIR", str(tmp_path / "dati"))
