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
from datetime import date, datetime, timezone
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


class DasDatumImDateinamen(unittest.TestCase):
    """Das schwächere Zeichen – deshalb nur mit ``--auch-dateinamen``.

    **Dieses Projekt hat sich an Dateinamen schon einmal verbrannt.**
    Ein Muster, das ``_<Ziffern>`` entfernte, machte aus
    ``IMG_20210110_113920`` den Stamm ``img``; damit hätte jedes
    Kamerabild denselben gehabt und alles wäre »dieselbe Aufnahme«
    gewesen. Darum hier: bekanntes Präfix **und** genau acht Ziffern
    **und** ein plausibles Datum.

    Am 03.12.2026 am echten Bestand gemessen: 1.566 von 2.141
    undatierten Bildern tragen ihr Datum im Namen – nicht nur die vom
    Handy, sondern auch die bearbeiteten Google-Fassungen, denen beim
    Bearbeiten das EXIF abhandenkam.
    """

    HEUTE = date(2026, 12, 3)

    def _zeit(self, name: str):
        from wolkenernte.datum import zeit_aus_namen

        return zeit_aus_namen(name, heute=self.HEUTE)

    def test_kamera_mit_uhrzeit(self) -> None:
        zeit = self._zeit("IMG_20240508_081232_753.jpg")
        self.assertEqual(zeit.strftime("%Y-%m-%d %H:%M:%S"),
                         "2024-05-08 08:12:32")

    def test_whatsapp_ohne_uhrzeit_bekommt_mittag(self) -> None:
        """**Nicht Mitternacht.**

        Ein Datum um 00:00 machte in diesem Projekt schon einmal fast
        jedes Bild zur »Nachtaufnahme«. Mittag ist für »irgendwann an
        diesem Tag« die am wenigsten falsche Annahme.
        """
        zeit = self._zeit("IMG-20250405-WA0012.jpg")
        self.assertEqual(zeit.strftime("%Y-%m-%d %H:%M"), "2025-04-05 12:00")

    def test_bildschirmfoto_und_aufzeichnung(self) -> None:
        self.assertEqual(
            self._zeit("Screenshot_20261203-135225_Proton Mail.png")
            .strftime("%Y-%m-%d %H:%M"), "2026-12-03 13:52")
        self.assertEqual(
            self._zeit("screen-20261124-123753.mp4")
            .strftime("%Y-%m-%d %H:%M"), "2026-11-24 12:37")

    def test_video(self) -> None:
        self.assertEqual(
            self._zeit("VID_20261004_120027691.mp4")
            .strftime("%Y-%m-%d %H:%M"), "2026-10-04 12:00")

    def test_angehaengtes_beiwerk_stoert_nicht(self) -> None:
        """»-bearbeitet«, »-EFFECTS«, »~2« – alles nach dem Datum."""
        zeit = self._zeit("IMG_20251007_192256867_HDR-EFFECTS-bearbeitet-2.jpg")
        self.assertEqual(zeit.strftime("%Y-%m-%d %H:%M"), "2025-10-07 19:22")

    def test_ohne_bekanntes_praefix_nichts(self) -> None:
        """**Der Kern der Absicherung.**

        ``Komoot-1777649484064.mp4`` trägt eine lange Zahl, und
        ``signal-2025-10-01-…`` sogar ein lesbares Datum – aber ohne
        bekanntes Präfix wird nicht geraten.
        """
        for name in ("Komoot-1777649484064.mp4",
                     "signal-2025-10-01-16-44-32-774.jpg",
                     "dialos-story-1080x1920.png",
                     "20240508_081232.jpg"):
            with self.subTest(name=name):
                self.assertIsNone(self._zeit(name))

    def test_unmoegliche_daten(self) -> None:
        for name in ("IMG_20260230_120000.jpg",      # 30. Februar
                     "IMG_20261345_120000.jpg",      # Monat 13
                     "IMG_19700101_120000.jpg"):     # vor 1995
            with self.subTest(name=name):
                self.assertIsNone(self._zeit(name))

    def test_aus_der_zukunft_kommt_kein_foto(self) -> None:
        self.assertIsNone(self._zeit("IMG_20991231_120000.jpg"))
        self.assertIsNone(self._zeit("IMG_20261204_120000.jpg"))

    def test_heute_geht_noch(self) -> None:
        self.assertIsNotNone(self._zeit("IMG_20261203_120000.jpg"))

    def test_unsinnige_uhrzeit_faellt_durch(self) -> None:
        self.assertIsNone(self._zeit("IMG_20240508_991232.jpg"))

    def test_die_zeit_traegt_eine_zeitzone(self) -> None:
        """Sonst landet sie beim Speichern als UTC in der Datenbank."""
        self.assertIsNotNone(self._zeit("IMG_20240508_081232.jpg").tzinfo)


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class DerSchalterEntscheidet(unittest.TestCase):
    """Ohne ``--auch-dateinamen`` bleibt der Dateiname unbeachtet."""

    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-namen-"))
        from PIL import Image

        datei = self.archiv / "ohne-datum" / "IMG_20240508_081232.jpg"
        datei.parent.mkdir(parents=True)
        Image.new("RGB", (32, 24), (10, 80, 120)).save(datei, "JPEG")
        bestand = Bestand(self.archiv)
        bestand.bild_merken(datei.stat().st_size, 777,
                            pfad="ohne-datum/IMG_20240508_081232.jpg")
        bestand.sichern()
        bestand.db.close()

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def test_ohne_schalter_wird_nichts_gefunden(self) -> None:
        gefunden, ohne = durchsehen(self.archiv)
        self.assertEqual(ohne, 1)
        self.assertEqual(gefunden, [])

    def test_mit_schalter_schon(self) -> None:
        gefunden, _ = durchsehen(self.archiv, auch_dateinamen=True)
        self.assertEqual(len(gefunden), 1)
        self.assertEqual(gefunden[0].woher, "Dateiname")
        self.assertEqual(gefunden[0].zeit.strftime("%Y-%m-%d"), "2024-05-08")

    def test_exif_hat_vorrang(self) -> None:
        """Wo beides da ist, gewinnt das Bild – auch bei Widerspruch."""
        from PIL import Image

        datei = self.archiv / "ohne-datum" / "IMG_20240508_081232.jpg"
        bild = Image.new("RGB", (32, 24), (10, 80, 120))
        exif = bild.getexif()
        exif[306] = "2019:03:01 07:00:00"
        exif.get_ifd(0x8769)[36867] = "2019:03:01 07:00:00"
        bild.save(datei, "JPEG", exif=exif)

        gefunden, _ = durchsehen(self.archiv, auch_dateinamen=True)
        self.assertEqual(gefunden[0].woher, "EXIF")
        self.assertEqual(gefunden[0].zeit.strftime("%Y-%m-%d"), "2019-03-01")
