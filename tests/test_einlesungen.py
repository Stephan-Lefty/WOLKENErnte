"""Wann wurde was eingelesen – und von wann ist das neueste Bild?

**Die zweite Frage ist die praktisch wichtigere.** Beim Anfordern eines
Google-Takeouts wird man nach einem Zeitraum gefragt; wer nicht weiß,
bis wann sein Archiv reicht, lädt alles erneut herunter und erfährt
erst an der Dublettenprüfung, wie wenig davon neu war.

Am 02.12.2026 am echten Bestand gerechnet: 12.329 Bilder aus zwei
Exporten, das neueste vom 12.09.2026, und 106 davon ganz ohne
Aufnahmedatum.
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from wolkenernte.bestand import ORT, Bestand
from wolkenernte.takeout import einlesung_merken, einlesungen
from wolkenernte.vorpruefung import (
    _ist_takeout,
    neuestes_aus_takeout,
    stand_je_quelle,
)


class DerVermerkUeberlebt(unittest.TestCase):
    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-einl-"))
        self.teile = [self.archiv / "takeout-A-001.zip",
                      self.archiv / "takeout-A-002.zip"]
        for teil in self.teile:
            teil.write_bytes(b"x" * 1000)

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def test_ohne_datenbank_ist_es_leer_und_kein_fehler(self) -> None:
        """Der Dialog geht auf, bevor je etwas erfasst wurde."""
        self.assertEqual(einlesungen(self.archiv), {})

    def test_es_wird_keine_datenbank_angelegt(self) -> None:
        """Ein Blick in die Liste darf nichts hinterlassen."""
        einlesungen(self.archiv)
        self.assertFalse((self.archiv / ORT).exists())

    def test_gemerkt_und_wiedergefunden(self) -> None:
        wann = datetime(2026, 12, 2, 19, 5)
        einlesung_merken(self.archiv, "takeout-A", self.teile,
                         gelesen_am=wann, geholt=29, uebergangen=6558)
        gefunden = einlesungen(self.archiv)["takeout-A"]
        self.assertEqual(gefunden.gelesen_am, wann)
        self.assertEqual(gefunden.teile, 2)
        self.assertEqual(gefunden.bytes, 2000)
        self.assertEqual(gefunden.geholt, 29)
        self.assertEqual(gefunden.uebergangen, 6558)

    def test_ein_zweiter_lauf_ersetzt_den_ersten(self) -> None:
        """Nicht zwei Zeilen – die Frage lautet »zuletzt«, nicht »je«."""
        einlesung_merken(self.archiv, "takeout-A", self.teile,
                         gelesen_am=datetime(2026, 12, 2, 19, 5), geholt=29)
        einlesung_merken(self.archiv, "takeout-A", self.teile,
                         gelesen_am=datetime(2026, 12, 3, 8, 0), geholt=0)
        alle = einlesungen(self.archiv)
        self.assertEqual(len(alle), 1)
        self.assertEqual(alle["takeout-A"].gelesen_am.day, 3)

    def test_eine_alte_datenbank_ohne_tabelle(self) -> None:
        """Der Normalzustand vor dieser Fassung – kein Fehlerfall."""
        ort = self.archiv / ORT
        ort.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(ort)
        db.execute("CREATE TABLE bild (id INTEGER PRIMARY KEY)")
        db.commit()
        db.close()
        self.assertEqual(einlesungen(self.archiv), {})

    def test_der_zeitpunkt_wird_uebergeben(self) -> None:
        """Nicht hier genommen – sonst ließe es sich nicht prüfen."""
        import inspect

        self.assertIn("gelesen_am",
                      inspect.signature(einlesung_merken).parameters)


def _archiv_mit(quellen: dict[str, list[tuple[str, str]]]) -> Path:
    """Ein Archiv, dessen Datenbank bestimmte Fundorte enthält.

    ``quellen`` bildet den Quellennamen auf Paare aus Pfad und
    Aufnahmedatum ab; ein leeres Datum heißt »kein Aufnahmedatum«.
    """
    archiv = Path(tempfile.mkdtemp(prefix="we-stand-"))
    bestand = Bestand(archiv)
    nummer = 0
    for quelle, eintraege in quellen.items():
        for pfad, wann in eintraege:
            nummer += 1
            # **Mittags, nicht um Mitternacht.** Gespeichert wird in
            # UTC; ein Datum um 00:00 Ortszeit rutscht dabei auf den
            # Vortag, und der Test prüfte dann die Zeitzone statt die
            # Abfrage.
            zeit = (datetime.fromisoformat(f"{wann}T12:00:00")
                    if wann else None)
            bild_id = bestand.bild_merken(nummer, nummer, aufgenommen=zeit)
            bestand.fundort_merken(bild_id, quelle, pfad)
    bestand.sichern()
    bestand.db.close()
    return archiv


class VonWannIstDasNeuesteBild(unittest.TestCase):
    def setUp(self) -> None:
        self.archiv = _archiv_mit({
            "takeout-20260912T165849Z-1-001.zip": [
                ("Takeout/Google Fotos/Fotos von 2026/a.jpg", "2026-09-12"),
                ("Takeout/Google Fotos/Fotos von 2019/b.jpg", "2019-06-22"),
            ],
            # **Der Fall, an dem die erste Fassung scheiterte.** Google
            # nannte einen Export am 02.12.2026 schlicht »Photos-1.zip«;
            # eine Erkennung über den Dateinamen hätte ihn übergangen.
            # Gefunden beim Hinsehen in den echten Download-Ordner.
            "Photos-1.zip": [
                ("Takeout/Google Photos/Photos from 2026/c.jpg",
                 "2026-11-30"),
            ],
            # Ein selbst benannter Ordner: zählt bewusst nicht mit, weil
            # niemand weiß, wann er entstand.
            "Eigene Scans": [("alt/d.jpg", "2026-12-01")],
            "ohne-datum.zip": [("Takeout/Google Fotos/e.jpg", "")],
        })

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def test_der_innere_pfad_erkennt_den_export(self) -> None:
        self.assertTrue(_ist_takeout(
            "Photos-1.zip", ["Takeout/Google Photos/x.jpg"]))
        self.assertTrue(_ist_takeout("takeout-alt", ["was/anderes.jpg"]))
        self.assertFalse(_ist_takeout("Eigene Scans", ["alt/d.jpg"]))

    def test_das_neueste_kommt_aus_dem_takeout(self) -> None:
        """Nicht aus dem selbst benannten Ordner, der jünger wäre."""
        stand = neuestes_aus_takeout(self.archiv)
        self.assertIsNotNone(stand)
        self.assertEqual(stand.neuestes, "2026-11-30")

    def test_bilder_ohne_datum_werden_gezaehlt(self) -> None:
        """Ohne diese Zahl läse sich die Angabe als Aussage über alles."""
        self.assertEqual(neuestes_aus_takeout(self.archiv).ohne_datum, 1)

    def test_je_quelle_getrennt(self) -> None:
        nach_namen = {s.quelle: s for s in stand_je_quelle(self.archiv)}
        eine = nach_namen["takeout-20260912T165849Z-1-001.zip"]
        self.assertEqual(eine.neuestes, "2026-09-12")
        self.assertEqual(eine.aeltestes, "2019-06-22")

    def test_ohne_takeout_kein_datum(self) -> None:
        """»Noch keiner eingelesen« ist nicht dasselbe wie »heute«."""
        leer = _archiv_mit({"Eigene Scans": [("alt/d.jpg", "2026-12-01")]})
        self.addCleanup(shutil.rmtree, leer, ignore_errors=True)
        self.assertIsNone(neuestes_aus_takeout(leer))

    def test_ohne_datenbank_kein_absturz(self) -> None:
        nichts = Path(tempfile.mkdtemp(prefix="we-leer-"))
        self.addCleanup(shutil.rmtree, nichts, ignore_errors=True)
        self.assertEqual(stand_je_quelle(nichts), [])
        self.assertIsNone(neuestes_aus_takeout(nichts))
