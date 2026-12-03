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

try:
    import PIL  # noqa: F401
    _HAT_PILLOW = True
except ImportError:
    _HAT_PILLOW = False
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

    def test_versteckte_ordner_zaehlen_auch(self) -> None:
        """**Der Dateiname allein genügt nicht.**

        Android legt seinen Zwischenspeicher in ``Pictures/.thumbnails``
        ab, und die Dateien darin heißen ganz normal. Am 03.12.2026 am
        Testgerät gezählt: 904 von 1.269 vermeintlich neuen Aufnahmen
        waren Vorschaubilder aus solchen Ordnern – die Zahl fiel von
        1.884 auf 972, als die Sperre griff.

        Dieselbe Verwechslung gab es im September schon einmal, als ein
        ``rglob`` über das eigene Archiv 1.470 Vorschaubilder aus
        ``.wolkenernte/vorschau/`` als Bestand eintrug.
        """
        from wolkenernte.handy import liegt_im_versteckten

        wurzel = Path("/handy/Pictures")
        self.assertTrue(liegt_im_versteckten(
            wurzel / ".thumbnails/1759.jpg", wurzel))
        self.assertTrue(liegt_im_versteckten(
            wurzel / "Album/.cache/x.jpg", wurzel))
        self.assertFalse(liegt_im_versteckten(
            wurzel / "Urlaub/IMG_1.jpg", wurzel))

    def test_die_datei_selbst_darf_punkte_im_namen_haben(self) -> None:
        """»mein.bild.jpg« ist kein versteckter Ordner."""
        from wolkenernte.handy import liegt_im_versteckten

        wurzel = Path("/handy/DCIM")
        self.assertFalse(liegt_im_versteckten(
            wurzel / "Camera/mein.bild.jpg", wurzel))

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
        datei.parent.mkdir(parents=True, exist_ok=True)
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

    def _bild(self, muster: int, breite: int = 320, hoehe: int = 240,
              guete: int = 90) -> bytes:
        """Ein Bild, das sich wie ein Foto verhält.

        **Weiche Verläufe und wenige große Flächen**, kein feines
        Muster. Der erste Anlauf nahm ein Schachbrett – und scheiterte
        genau daran: Dieselbe Aufnahme einmal mit Güte 95 und einmal
        mit 40 gespeichert ergab Fingerabdrücke im Abstand 5, über der
        Schwelle 3. Ein feines Muster ist maximal empfindlich für
        JPEG-Artefakte; ein Foto ist es nicht. Mit dieser Vorlage
        gemessen: derselbe Inhalt stark komprimiert ergibt Abstand 1,
        auf halbe Kantenlänge verkleinert Abstand 2, ein anderes Bild
        Abstand 18.

        Dieselbe Falle steht in CLAUDE.md – Testmuster müssen relativ
        zur Bildgröße definiert sein und dürfen beim Verkleinern nicht
        zu gleichmäßigem Grau werden.
        """
        import io

        from PIL import Image

        bild = Image.new("RGB", (breite, hoehe))
        pixel = bild.load()
        for x in range(breite):
            for y in range(hoehe):
                himmel = int(200 - 120 * y / hoehe)
                oben = y < hoehe * 0.45
                rot = himmel if oben else int(60 + 90 * (x / breite))
                gruen = (int(himmel * 0.9) if oben
                         else int(100 + 60 * (y / hoehe)))
                blau = 230 if oben else int(40 + 30 * muster)
                if muster and (x // (breite // 3)) == muster % 3 \
                        and y > hoehe * 0.5:
                    rot, gruen, blau = 230, 220, 200
                pixel[x, y] = (min(rot, 255), min(gruen, 255), min(blau, 255))
        puffer = io.BytesIO()
        bild.save(puffer, "JPEG", quality=guete)
        return puffer.getvalue()

    @unittest.skipUnless(_HAT_PILLOW, "ohne Pillow")
    def test_abweichende_groesse_wird_geurteilt(self) -> None:
        gut = self._bild(1, guete=95)
        sparsam = self._bild(1, guete=30)
        self._im_archiv("IMG_1.jpg", sparsam)
        datei = self._am_handy("IMG_1.jpg", gut)
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(len(ergebnis.abweichend), 1,
                         f"nicht als Fassung erkannt: {ergebnis}")
        handy_datei, archivpfad, _ = ergebnis.abweichend[0]
        self.assertEqual(handy_datei, datei)
        self.assertEqual(archivpfad, "IMG_1.jpg")

    @unittest.skipUnless(_HAT_PILLOW, "ohne Pillow")
    def test_gleicher_name_aber_anderes_bild_wird_nicht_gepaart(self) -> None:
        """**Der Fall, der Stufe 2 gefährlich machen würde.**

        Im Bestand des Entwicklers sind 157 Dateinamen doppelt
        vergeben, und WhatsApp vergibt »IMG-20230522-WA0000.jpg« ohne
        jede Rücksicht auf Eindeutigkeit. Würde allein der Name
        entscheiden, verglichen das Programm zwei **verschiedene**
        Aufnahmen und erklärte eine davon zur schlechteren Fassung –
        in Stufe 2 wäre das ein Löschbefehl auf das falsche Bild.

        Der Wahrnehmungs-Fingerabdruck verhindert das. Findet sich kein
        Partner, gilt die Datei als neu: zwei Bilder im Archiv sind
        besser als eine falsche Entscheidung.
        """
        self._im_archiv("IMG-20230522-WA0000.jpg", self._bild(0))
        datei = self._am_handy("IMG-20230522-WA0000.jpg", self._bild(2))
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(ergebnis.abweichend, [],
                         "zwei verschiedene Bilder wurden gepaart")
        self.assertEqual(ergebnis.neu, [datei])

    @unittest.skipUnless(_HAT_PILLOW, "ohne Pillow")
    def test_bei_mehreren_namensgleichen_gewinnt_der_fingerabdruck(self) -> None:
        """Nicht der erste Treffer in der Datenbank – der passende."""
        self._im_archiv("DSC02541.JPG", self._bild(0))
        self._im_archiv("unterordner/DSC02541.JPG", self._bild(2, guete=30))
        datei = self._am_handy("DSC02541.JPG", self._bild(2, guete=95))
        ergebnis = abgleichen(self.archiv, [datei])
        self.assertEqual(len(ergebnis.abweichend), 1, str(ergebnis))
        self.assertEqual(ergebnis.abweichend[0][1],
                         "unterordner/DSC02541.JPG")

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
