"""Ein angeschlossenes Handy als Quelle.

Gegen ein echtes Gerät lässt sich hier nichts prüfen – in der CI hängt
keines am USB. Geprüft wird darum das, woran es am 03.12.2026 am
echten Motorola edge 50 neo hing: die Papierkorbsperre, das Lesen der
Gerätekennung und der Abgleich gegen das Archiv.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from wolkenernte.bestand import Bestand
from wolkenernte.handy import (
    GESPERRT,
    Geraet,
    _lesbar,
    abgleichen,
    ist_gesperrt,
)


class DerPapierkorbBleibtDrausen(unittest.TestCase):
    """**Stephans Regel, wörtlich: »Papierkorb immer außen vor lassen«.**

    ``.trashed-`` ist Androids Papierkorb – gelöschte Bilder, die auf
    ihre endgültige Entfernung warten. Sie zu ernten hieße, eine
    Entscheidung des Anwenders unbemerkt rückgängig zu machen. Am
    Testgerät lagen sechs davon mitten zwischen 550 echten Aufnahmen,
    und zwar ganz vorn in der alphabetischen Reihenfolge: Eine
    Stichprobe der ersten Dateien hätte **nur** Papierkorb erwischt.
    """

    def test_androids_papierkorb(self) -> None:
        self.assertTrue(ist_gesperrt(
            ".trashed-1798024319-IMG_20261123_120917185_DOC.jpg"))

    def test_halb_geschriebene_dateien(self) -> None:
        """``.pending-`` wird gerade geschrieben – ein halbes Bild."""
        self.assertTrue(ist_gesperrt(".pending-1798024319-IMG_1234.jpg"))

    def test_sonstige_versteckte(self) -> None:
        self.assertTrue(ist_gesperrt(".nomedia"))

    def test_echte_aufnahmen_nicht(self) -> None:
        for name in ("IMG_20261129_131330794_HDR.jpg",
                     "VID_20261004_120027691.mp4",
                     "Screenshot_20261016-102130.png"):
            with self.subTest(name=name):
                self.assertFalse(ist_gesperrt(name))

    def test_die_sperre_steht_an_einer_stelle(self) -> None:
        """Damit niemand sie an zweiter Stelle vergisst."""
        self.assertIn(".trashed-", GESPERRT)
        self.assertIn(".pending-", GESPERRT)


class DerGeraetenameWirdLesbar(unittest.TestCase):
    """Und die Seriennummer verschwindet dabei.

    gvfs nennt das Gerät ``motorola_motorola_edge_50_neo_AB12CD34EF``.
    Das Letzte ist die Seriennummer – sie sagt dem Anwender nichts und
    hat in einem Protokoll oder einem Bildschirmfoto nichts verloren.
    """

    def test_seriennummer_faellt_weg(self) -> None:
        self.assertEqual(
            _lesbar("motorola_motorola_edge_50_neo_AB12CD34EF"),
            "motorola edge 50 neo")

    def test_doppelter_hersteller_faellt_weg(self) -> None:
        self.assertEqual(_lesbar("samsung_samsung_galaxy_s21"),
                         "samsung galaxy s21")

    def test_ohne_seriennummer_bleibt_alles(self) -> None:
        self.assertEqual(_lesbar("fairphone_5"), "fairphone 5")

    def test_eine_leere_kennung_stuerzt_nicht_ab(self) -> None:
        self.assertEqual(_lesbar(""), "")


class DerAbgleichOhneUebertragung(unittest.TestCase):
    """Name und Größe beantworten das meiste, ohne ein Byte zu holen.

    Am Testgerät waren das 533 von 550 Aufnahmen in 0,2 Sekunden.
    Gelesen wird nur, wo sie abweichen – 14 Dateien statt 550.
    """

    def setUp(self) -> None:
        self.ordner = Path(tempfile.mkdtemp(prefix="we-handy-"))
        self.archiv = self.ordner / "archiv"
        self.handy = self.ordner / "handy"
        self.archiv.mkdir()
        self.handy.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.ordner, ignore_errors=True)

    def _im_archiv(self, name: str, inhalt: bytes) -> None:
        datei = self.archiv / name
        datei.write_bytes(inhalt)
        bestand = Bestand(self.archiv)
        bestand.bild_merken(len(inhalt), abs(hash(name)) % 10**9, pfad=name)
        bestand.sichern()
        bestand.db.close()

    def _am_handy(self, name: str, inhalt: bytes) -> Path:
        datei = self.handy / name
        datei.write_bytes(inhalt)
        return datei

    def test_gleicher_name_und_groesse_ist_schon_da(self) -> None:
        self._im_archiv("IMG_1.jpg", b"x" * 500)
        datei = self._am_handy("IMG_1.jpg", b"x" * 500)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(ergebnis.schon_da, [datei])
        self.assertEqual(ergebnis.neu, [])

    def test_unbekannter_name_und_unbekannte_groesse_ist_neu(self) -> None:
        self._im_archiv("IMG_1.jpg", b"x" * 500)
        datei = self._am_handy("IMG_2.jpg", b"y" * 777)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(ergebnis.neu, [datei])

    def test_gleiche_groesse_unter_anderem_namen_gilt_als_bekannt(self) -> None:
        """Bilder werden beim Übernehmen umbenannt, wenn der Name belegt ist.

        Die Größe allein beweist nichts – als Vorfilter taugt sie, und
        den Beweis führt das Ernten später über die Prüfsumme.
        """
        self._im_archiv("IMG_1.jpg", b"x" * 500)
        datei = self._am_handy("ganz_anders.jpg", b"z" * 500)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(ergebnis.schon_da, [datei])

    def test_abweichende_groesse_wird_geurteilt(self) -> None:
        self._im_archiv("IMG_1.jpg", b"x" * 500)
        datei = self._am_handy("IMG_1.jpg", b"x" * 900)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(len(ergebnis.abweichend), 1)
        handy_datei, archivpfad, _ = ergebnis.abweichend[0]
        self.assertEqual(handy_datei, datei)
        self.assertEqual(archivpfad, "IMG_1.jpg")

    def test_ohne_datenbank_ist_alles_neu(self) -> None:
        datei = self._am_handy("IMG_1.jpg", b"x" * 500)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(ergebnis.neu, [datei])

    def test_die_bilanz_sagt_es_in_worten(self) -> None:
        self._im_archiv("IMG_1.jpg", b"x" * 500)
        schon = self._am_handy("IMG_1.jpg", b"x" * 500)
        neu = self._am_handy("IMG_9.jpg", b"q" * 321)
        text = str(abgleichen(self.archiv, [schon, neu]))
        self.assertIn("1 neu", text)
        self.assertIn("1 schon im Archiv", text)


class EinNichtEingehaengtesGeraet(unittest.TestCase):
    def test_bilder_verlangt_einen_einhaengepunkt(self) -> None:
        from wolkenernte.handy import HandyFehler, bilder

        geraet = Geraet(name="probe", aktivierung="mtp://probe/")
        self.assertFalse(geraet.eingehaengt)
        with self.assertRaises(HandyFehler):
            bilder(geraet)
