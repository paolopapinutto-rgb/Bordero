"""Archivio dei brani sicuri: i brani confermati a mano (corretti nel riquadro o resi verdi con
«Rendi attendibile»). Quando lo stesso brano ricompare, da qualunque cartella o CSV, è subito
pronto, senza cercarlo di nuovo.

Lo stesso brano si riconosce da titolo e artista puliti (la stessa pulizia della ricerca):
«Living on my own grid&edit» e «Living On My Own (Extended Mix)» di Freddie Mercury sono
la stessa voce."""
import datetime
import json
import os

from .store import data_dir
from .text import clean_title, main_artist, norm


def key(title, artist):
    return norm(clean_title(title or "")) + "|" + norm(main_artist(artist or ""))


class Archive:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "archivio.json")
        self.items = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.items = data.get("brani", {}) if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.items = {}

    def __len__(self):
        return len(self.items)

    def get(self, title, artist):
        return self.items.get(key(title, artist))

    def put(self, row, extra=(), save=True):
        """Salva (o aggiorna) il brano confermato; extra: altre coppie (titolo, artista) con cui
        riconoscerlo (per esempio il titolo com'era prima di una correzione)."""
        if not (row.composers or row.lyricists):
            return
        entry = {"title": row.title, "artist": row.artist, "composers": list(row.composers),
                 "lyricists": list(row.lyricists), "iswc": row.iswc or "",
                 "saved": datetime.date.today().isoformat()}
        for t, a in [(row.title, row.artist), *extra]:
            if t:
                self.items[key(t, a)] = entry
        if save:
            self.save()

    def import_memory(self, memory):
        """Le conferme già fatte (brani «a mano» in memoria.json, anche di prima dell'archivio)
        entrano nell'archivio; quelle già presenti non vengono toccate. Quante ne aggiunge."""
        from .store import Row
        n = 0
        for d in list(memory.rows.values()):
            if not isinstance(d, dict) or d.get("source") != "a mano":
                continue
            if not (d.get("composers") or d.get("lyricists")) or not d.get("title"):
                continue
            if key(d.get("title"), d.get("artist", "")) in self.items:
                continue
            try:
                self.put(Row.from_dict(d), save=False)
                n += 1
            except (TypeError, ValueError):
                continue
        if n:
            self.save()
        return n

    def entries(self):
        """Voci per la finestra di gestione: [(chiavi, voce)], una per brano (le chiavi in più
        sono i modi alternativi con cui lo stesso brano viene riconosciuto)."""
        groups = {}
        for k, e in self.items.items():
            g = (e.get("title", ""), e.get("artist", ""), tuple(e.get("composers", [])),
                 tuple(e.get("lyricists", [])))
            groups.setdefault(g, ([], e))[0].append(k)
        return sorted(groups.values(), key=lambda ke: (ke[1].get("title", "").lower(),
                                                       ke[1].get("artist", "").lower()))

    def remove_keys(self, keys):
        n = sum(self.items.pop(k, None) is not None for k in keys)
        if n:
            self.save()
        return n

    def remove(self, k):
        if self.items.pop(k, None) is not None:
            self.save()

    def remove_row(self, title, artist):
        self.remove(key(title, artist))

    def apply(self, row):
        """Se il brano è nell'archivio lo compila (verde, fonte «archivio»). True se l'ha fatto."""
        if row.source in ("a mano", "archivio"):
            return False
        e = self.get(row.title, row.artist)
        if not e:
            return False
        row.composers, row.lyricists = list(e["composers"]), list(e["lyricists"])
        row.iswc = e.get("iswc") or row.iswc
        row.source, row.confidence = "archivio", 1.0
        row.note = f"dall'archivio dei brani sicuri (confermato il {_date_it(e.get('saved', ''))})"
        return True

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"versione": 1, "brani": self.items}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def export(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"versione": 1, "brani": self.items}, f, ensure_ascii=False, indent=1)

    def import_(self, path):
        """Unisce un archivio esportato (le voci già presenti vengono aggiornate). Restituisce
        quante voci sono state lette."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("brani", {}) if isinstance(data, dict) else {}
        n = 0
        for k, e in items.items():
            if isinstance(e, dict) and (e.get("composers") or e.get("lyricists")):
                self.items[k] = e
                n += 1
        self.save()
        return n


def _date_it(iso):
    try:
        return datetime.date.fromisoformat(iso).strftime("%d/%m/%Y")
    except ValueError:
        return iso or "?"
