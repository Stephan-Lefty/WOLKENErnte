"""Fehlende Aufnahmedaten nachtragen.

**Warum es diesen Befehl gibt.** Bis 0.5.2 las ``erfassen`` das
Aufnahmedatum nur aus Googles JSON-Dateien. Wer aus einer Quelle ohne
solche erntete, bekam die Bilder korrekt in die Jahresordner und
trotzdem ohne Datum in die Datenbank. Am 03.12.2026 traf das am
eigenen Bestand 338 Bilder.

**Und warum nicht einfach ``erfassen``.** Der erste Versuch war
``wolkenernte erfassen <Archiv>`` ohne Quellenangabe – und reparierte
nichts, weil dieser Weg nur Größe, Prüfsumme und Pfad schreibt. Das
Programm sagt es sogar selbst (»Orte, Titel und Alben stehen in den
Quellen und kommen dabei nicht dazu«), bloß hatte es niemand gelesen.
Eine halbe Stunde Laufzeit für nichts.
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from wolkenernte.bestand import Bestand
from wolkenernte.datum import durchsehen, nachtragen

try:
    from PIL import Image
    HAT_PILLOW = True
except ImportError:
    HAT_PILLOW = False


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class EinArchivMitLuecken(unittest.TestCase):
    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-datum-"))
        self.bestand = Bestand(self.archiv)

    def tearDown(self) -> None:
        self.bestand.db.close()
        shutil.rmtree(self.archiv, ignore_errors=True)

    def _bild(self, pfad: str, exif_zeit: str | None) -> Path:
        datei = self.archiv / pfad
        datei.parent.mkdir(parents=True, exist_ok=True)
        bild = Image.new("RGB", (48, 32), (90, 120, 70))
        if exif_zeit:
            werte = bild.getexif()
            werte[306] = exif_zeit
            werte.get_ifd(0x8769)[36867] = exif_zeit
            bild.save(datei, "JPEG", exif=werte)
        else:
            bild.save(datei, "JPEG")
        return datei

    def _zeile(self, pfad: str, nummer: int, zeit=None) -> int:
        datei = self.archiv / pfad
        return self.bestand.bild_merken(
            datei.stat().st_size, nummer, pfad=pfad, aufgenommen=zeit)

    def test_das_datum_wird_nachgetragen(self) -> None:
        self._bild("2026/2026-09/a.jpg", "2026:09:25 07:07:37")
        kennung = self._zeile("2026/2026-09/a.jpg", 1)
        self.bestand.sichern()

        gefunden, ohne = durchsehen(self.archiv)
        self.assertEqual(ohne, 1)
        self.assertEqual(len(gefunden), 1)
        self.assertEqual(gefunden[0].zeit.strftime("%Y-%m-%d %H:%M"),
                         "2026-09-25 07:07")

        self.assertEqual(nachtragen(self.archiv, gefunden), 1)

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        zeit, = db.execute("SELECT aufgenommen FROM bild WHERE id = ?",
                           (kennung,)).fetchone()
        self.assertTrue(zeit.startswith("2026-09-25"), zeit)

    def test_ein_vorhandenes_datum_wird_nicht_angefasst(self) -> None:
        """Es ist besser begründet – es kam aus den Metadaten der Quelle."""
        self._bild("2026/2026-09/b.jpg", "2026:09:25 07:07:37")
        self._zeile("2026/2026-09/b.jpg", 2,
                    datetime(2020, 5, 1, 10, tzinfo=timezone.utc))
        self.bestand.sichern()

        gefunden, ohne = durchsehen(self.archiv)
        self.assertEqual(ohne, 0, "eine Zeile mit Datum wurde angesehen")
        self.assertEqual(gefunden, [])

    def test_ohne_exif_bleibt_es_leer(self) -> None:
        """Bildschirmfotos und Videos tragen keines – das ist kein Fehler."""
        self._bild("ohne-datum/c.jpg", None)
        self._zeile("ohne-datum/c.jpg", 3)
        self.bestand.sichern()

        gefunden, ohne = durchsehen(self.archiv)
        self.assertEqual(ohne, 1)
        self.assertEqual(gefunden, [],
                         "ein Datum erfunden, wo keines im Bild steht")

    def test_eine_fehlende_datei_stoppt_nichts(self) -> None:
        self._bild("2026/2026-09/d.jpg", "2026:09:25 07:07:37")
        self._zeile("2026/2026-09/d.jpg", 4)
        self.bestand.bild_merken(99, 5, pfad="2026/2026-09/weg.jpg")
        self.bestand.sichern()

        gefunden, ohne = durchsehen(self.archiv)
        self.assertEqual(ohne, 2)
        self.assertEqual(len(gefunden), 1)

    def test_das_update_prueft_noch_einmal(self) -> None:
        """Zwischen Durchsehen und Schreiben kann etwas dazwischenkommen.

        Eine Reparatur darf nichts überschreiben, was sie vorher nicht
        gesehen hat – deshalb steht die Bedingung auch im UPDATE.
        """
        self._bild("2026/2026-09/e.jpg", "2026:09:25 07:07:37")
        kennung = self._zeile("2026/2026-09/e.jpg", 6)
        self.bestand.sichern()

        gefunden, _ = durchsehen(self.archiv)
        self.assertEqual(len(gefunden), 1)

        # Jemand anders war schneller.
        self.bestand.db.execute(
            "UPDATE bild SET aufgenommen = ? WHERE id = ?",
            ("2015-01-01T00:00:00+00:00", kennung))
        self.bestand.db.commit()

        self.assertEqual(nachtragen(self.archiv, gefunden), 0)
        zeit, = self.bestand.db.execute(
            "SELECT aufgenommen FROM bild WHERE id = ?",
            (kennung,)).fetchone()
        self.assertTrue(zeit.startswith("2015-01-01"), zeit)

    def test_die_zeit_wird_als_utc_abgelegt(self) -> None:
        """Wie überall sonst in der Datenbank – sonst sortiert nichts mehr."""
        self._bild("2026/2026-09/f.jpg", "2026:09:25 07:07:37")
        self._zeile("2026/2026-09/f.jpg", 7)
        self.bestand.sichern()
        gefunden, _ = durchsehen(self.archiv)
        nachtragen(self.archiv, gefunden)

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        zeit, = db.execute(
            "SELECT aufgenommen FROM bild WHERE aufgenommen IS NOT NULL"
        ).fetchone()
        self.assertTrue(zeit.endswith("+00:00"), zeit)


class OhneArchivKeinAbsturz(unittest.TestCase):
    def test_leeres_verzeichnis(self) -> None:
        leer = Path(tempfile.mkdtemp(prefix="we-datum-leer-"))
        self.addCleanup(shutil.rmtree, leer, ignore_errors=True)
        self.assertEqual(durchsehen(leer), ([], 0))
        self.assertEqual(nachtragen(leer, []), 0)
