"""Archivio dei brani sicuri."""
from bordero import archive
from bordero.store import Row


def test_stesso_brano_con_titolo_sporco(tmp_path):
    a = archive.Archive(str(tmp_path / "archivio.json"))
    r = Row(path="x", title="Living On My Own", artist="Freddie Mercury",
            composers=["Freddie Mercury"], source="a mano", confidence=1.0)
    a.put(r)
    again = archive.Archive(str(tmp_path / "archivio.json"))       # riletto dal disco
    assert len(again) == 1
    other = Row(path="csv:y", title="Living on my own grid&edit", artist="FREDDIE MERCURY")
    assert again.apply(other)
    assert other.composers == ["Freddie Mercury"] and other.source == "archivio"
    assert other.level == "verde" and "dall'archivio" in other.note
    assert not again.apply(Row(path="z", title="Living on my own", artist="Altro Artista"))


def test_non_tocca_i_brani_a_mano_e_si_puo_togliere(tmp_path):
    a = archive.Archive(str(tmp_path / "archivio.json"))
    a.put(Row(path="x", title="Sola", artist="Nessuno", composers=["A"], source="a mano"))
    mine = Row(path="y", title="Sola", artist="Nessuno", composers=["B"], source="a mano")
    assert not a.apply(mine) and mine.composers == ["B"]
    a.remove_row("Sola (Extended Mix)", "Nessuno")
    assert len(a) == 0
    a.put(Row(path="x", title="Vuoto", artist="Nessuno"))        # senza autori: niente
    assert len(a) == 0


def test_esporta_e_importa(tmp_path):
    a = archive.Archive(str(tmp_path / "a.json"))
    a.put(Row(path="x", title="Sola", artist="Nessuno", composers=["A"], source="a mano"),
          extra=[("Sola grid", "Nessuno")])
    out = str(tmp_path / "copia.json")
    a.export(out)
    b = archive.Archive(str(tmp_path / "b.json"))
    assert b.import_(out) == 1 and b.get("Sola", "Nessuno")["composers"] == ["A"]


def test_conferme_gia_fatte_da_memoria(tmp_path):
    """I brani «a mano» di memoria.json (anche di prima dell'archivio) entrano nell'archivio;
    gli altri no."""
    from bordero.store import Memory
    mem = Memory(str(tmp_path / "mem.json"))
    mem.put(Row(path="csv:sola|nessuno", title="Sola", artist="Nessuno", composers=["A"],
                source="a mano", confidence=1.0))
    mem.put(Row(path="csv:volare|modugno", title="Volare", artist="Modugno", composers=["B"],
                source="MusicBrainz", confidence=0.95))
    mem.put(Row(path="csv:vuoto|x", title="Vuoto", artist="X", source="a mano"))
    a = archive.Archive(str(tmp_path / "archivio.json"))
    assert a.import_memory(mem) == 1 and a.get("Sola grid", "Nessuno")["composers"] == ["A"]
    assert a.get("Volare", "Modugno") is None
    assert a.import_memory(mem) == 0                     # già presenti: niente di nuovo
