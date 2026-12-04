"""Welche von zwei Fassungen die bessere ist.

**Die Zahlen hier sind gemessen, nicht ausgedacht.** Am 03.12.2026
wurden 550 Aufnahmen eines Motorola edge 50 neo gegen ein Archiv aus
15.191 Dateien gehalten. 533 waren bytegleich schon da, 3 unbekannt,
14 wichen ab – und genau diese 14 stehen hier als Testfälle, mit ihren
echten Maßen und Größen.

Sie widerlegen die naheliegende Regel »nimm die größere Datei«
dreifach, und jede Widerlegung ist ein eigener Test.
"""

from __future__ import annotations

import unittest

from wolkenernte.fassungen import Fassung, Urteil, in_worten, vergleichen


def _f(breite: int, hoehe: int, megabyte: float, name: str = "x.jpg"):
    return Fassung(name, int(megabyte * 1e6), breite, hoehe)


class DieGemessenenFaelle(unittest.TestCase):
    """Jeder dieser Fälle lag am 03.12.2026 wirklich so vor."""

    def test_zuschnitt_wird_nicht_entschieden(self) -> None:
        """IMG_20260109_110958675_HDR – der wichtigste Fall.

        Handy 1854×2781, Archiv 4096×3072. Das Archiv hat mehr als
        doppelt so viele Pixel – und wäre nach jeder naiven Regel »die
        bessere«. Es ist aber **ein anderes Bild**: Die Seitenverhält-
        nisse sind 1,50 gegen 1,33, die Handyfassung ist ein
        absichtlicher Zuschnitt. Wer hier aufräumt, wirft eine
        Bearbeitung weg.
        """
        self.assertIs(
            vergleichen(_f(1854, 2781, 0.84), _f(4096, 3072, 2.73)),
            Urteil.VERSCHIEDEN)

    def test_weitere_zuschnitte(self) -> None:
        for links, rechts in (((1965, 1131, 0.28), (4096, 3072, 2.02)),
                              ((2257, 1876, 0.29), (4096, 3072, 1.31)),
                              ((3315, 2149, 1.50), (4096, 3072, 2.21)),
                              ((2827, 2828, 3.20), (4153, 2828, 4.57)),
                              ((1635, 2907, 0.97), (4096, 3072, 4.18))):
            with self.subTest(links=links):
                self.assertIs(vergleichen(_f(*links), _f(*rechts)),
                              Urteil.VERSCHIEDEN)

    def test_googles_sparfassung_wird_erkannt(self) -> None:
        """IMG_20261129_090446080_HDR_PORTRAIT – der lohnende Fall.

        4096×3072 auf beiden Seiten, aber 1,27 MB auf dem Handy gegen
        0,93 MB im Archiv. Gleiche Pixel, weniger Daten: Die
        Archivfassung wurde nachträglich zusammengedrückt – Googles
        »Speicherplatz sparen«. Das Handy hat das Original.
        """
        self.assertIs(
            vergleichen(_f(4096, 3072, 1.27), _f(4096, 3072, 0.93)),
            Urteil.LINKS)

    def test_gedrehte_ablage_ist_dieselbe_aufnahme(self) -> None:
        """IMG_20250511_114420476_HDR_PORTRAIT – die Falle.

        Handy 2304×4096, Archiv 4096×2304. Identische Pixelzahl, nur
        anders herum abgelegt – die eine Fassung hat die
        EXIF-Aufnahmerichtung schon eingerechnet. Ohne Normierung auf
        »lange Seite durch kurze« gälten sie als verschiedene Bilder,
        und der lohnende Fall ginge verloren.
        """
        self.assertIs(
            vergleichen(_f(2304, 4096, 1.17), _f(4096, 2304, 0.44)),
            Urteil.LINKS)

    def test_archiv_mit_mehr_daten(self) -> None:
        """IMG_20260109_112045920 – andersherum derselbe Fall."""
        self.assertIs(
            vergleichen(_f(4096, 3072, 1.82), _f(4096, 3072, 2.58)),
            Urteil.RECHTS)


class DieRegelImEinzelnen(unittest.TestCase):
    def test_bytegleich(self) -> None:
        self.assertIs(vergleichen(_f(100, 100, 1.0), _f(100, 100, 1.0)),
                      Urteil.GLEICH)

    def test_mehr_pixel_gewinnt(self) -> None:
        """Bei gleichem Seitenverhältnis – und sogar mit weniger Daten.

        Eine sparsam gespeicherte 4000er-Fassung ist mehr wert als eine
        üppig gespeicherte 2000er.
        """
        self.assertIs(vergleichen(_f(4000, 3000, 1.0), _f(2000, 1500, 9.0)),
                      Urteil.LINKS)

    def test_ohne_masse_wird_nicht_geurteilt(self) -> None:
        """Videos und kaputte Dateien.

        Bei einem Video sagt die Dateigröße gar nichts – ein anderer
        Schnitt ist kürzer und deshalb kleiner.
        """
        self.assertIs(vergleichen(Fassung("a.mp4", 90_000_000),
                                  Fassung("b.mp4", 10_000_000)),
                      Urteil.UNKLAR)

    def test_kleiner_rundungsunterschied_ist_kein_zuschnitt(self) -> None:
        """Eine Bearbeitung, die auf gerade Maße rundet.

        4096×3072 ist 1,3333, 4095×3072 ist 1,3330 – dasselbe Bild.
        """
        self.assertIs(vergleichen(_f(4096, 3072, 2.0), _f(4095, 3072, 1.0)),
                      Urteil.LINKS)

    def test_deutlich_anderes_verhaeltnis_ist_ein_zuschnitt(self) -> None:
        self.assertIs(vergleichen(_f(4000, 3000, 2.0), _f(4000, 2000, 2.0)),
                      Urteil.VERSCHIEDEN)

    def test_null_pixel_stuerzt_nicht_ab(self) -> None:
        self.assertEqual(Fassung("x", 1, 0, 0).seitenverhaeltnis, 0.0)


class DerGrundStehtDabei(unittest.TestCase):
    """Ein Urteil ohne Begründung kann niemand nachprüfen."""

    def test_zuschnitt_nennt_den_grund(self) -> None:
        links, rechts = _f(1854, 2781, 0.84), _f(4096, 3072, 2.73)
        text = in_worten(vergleichen(links, rechts), links, rechts)
        self.assertIn("anderer Bildausschnitt", text)
        self.assertIn("1854×2781", text)
        self.assertIn("4096×3072", text)

    def test_kompression_nennt_den_grund(self) -> None:
        links, rechts = _f(4096, 3072, 1.27), _f(4096, 3072, 0.93)
        text = in_worten(vergleichen(links, rechts), links, rechts)
        self.assertIn("zusammengedrückt", text)

    def test_mehr_pixel_nennt_den_grund(self) -> None:
        links, rechts = _f(4000, 3000, 1.0), _f(2000, 1500, 1.0)
        text = in_worten(vergleichen(links, rechts), links, rechts)
        self.assertIn("mehr Pixel", text)


class KnapperVorsprungEntscheidetNichts(unittest.TestCase):
    """**Sonst entscheidet Rauschen über eine Datei.**

    Im Probelauf am 03.12.2026 standen Paare wie »4618×3464 2,93 MB
    gegen 4618×3464 2,93 MB« zur Wegräumung an – ein paar Byte
    Unterschied, erzeugt von einem anderen JPEG-Kodierer oder einem
    Metadatenfeld. Die echten Fälle liegen weit darüber: Googles
    Sparfassungen waren 37 % und 143 % kleiner.
    """

    def test_ein_prozent_ist_nichts(self) -> None:
        self.assertIs(vergleichen(_f(4618, 3464, 2.93), _f(4618, 3464, 2.90)),
                      Urteil.UNKLAR)

    def test_siebenunddreissig_prozent_sind_etwas(self) -> None:
        """Der gemessene Google-Fall."""
        self.assertIs(vergleichen(_f(4096, 3072, 1.27), _f(4096, 3072, 0.93)),
                      Urteil.LINKS)

    def test_genau_an_der_grenze(self) -> None:
        from wolkenernte.fassungen import MINDESTVORSPRUNG

        knapp = 1.0 * (1 + MINDESTVORSPRUNG - 0.001)
        reicht = 1.0 * (1 + MINDESTVORSPRUNG + 0.001)
        self.assertIs(vergleichen(_f(100, 100, knapp), _f(100, 100, 1.0)),
                      Urteil.UNKLAR)
        self.assertIs(vergleichen(_f(100, 100, reicht), _f(100, 100, 1.0)),
                      Urteil.LINKS)

    def test_mehr_pixel_braucht_keinen_vorsprung(self) -> None:
        """Die Grenze gilt nur bei gleicher Pixelzahl."""
        self.assertIs(vergleichen(_f(4000, 3000, 1.0), _f(2000, 1500, 1.0)),
                      Urteil.LINKS)

    def test_der_grund_nennt_den_knappen_abstand(self) -> None:
        links, rechts = _f(4618, 3464, 2.93), _f(4618, 3464, 2.90)
        text = in_worten(vergleichen(links, rechts), links, rechts)
        self.assertIn("zu gering", text)


class EineBearbeitungIstKeineSchlechtereFassung(unittest.TestCase):
    """»-EFFECTS« und »-bearbeitet« sind eigene Entscheidungen.

    Google hängt sie an, wenn jemand ein Bild in Google Fotos
    bearbeitet hat. Für den Fingerabdruck sieht die Bearbeitung aus wie
    dasselbe Bild – wer sie zugunsten des Originals wegräumt, wirft
    eine Entscheidung des Anwenders weg, genau wie bei einem Zuschnitt.
    """

    def test_erkannt(self) -> None:
        from wolkenernte.fassungen import ist_bearbeitet

        for name in ("2022/IMG_20220711_210932-EFFECTS.jpg",
                     "ohne-datum/IMG_20240811_135831-EFFECTS-bearbeitet.jpg",
                     "x/foto-edited.jpg", "x/foto-EDIT-2.jpg"):
            with self.subTest(name=name):
                self.assertTrue(ist_bearbeitet(name))

    def test_gewoehnliche_namen_nicht(self) -> None:
        from wolkenernte.fassungen import ist_bearbeitet

        for name in ("2022/IMG_20220711_210932.jpg",
                     "2022/IMG_20220711_210932-2.jpg",
                     "x/bearbeitungsstation.jpg"):
            with self.subTest(name=name):
                self.assertFalse(ist_bearbeitet(name))


class EinPixelIstKeineAufloesung(unittest.TestCase):
    """**Am 04.12.2026 am echten Bestand aufgefallen.**

    ``607×1080`` stand gegen ``607×1079`` zur Wegräumung an, begründet
    mit »mehr Pixel« – eine Bildzeile Unterschied. Der
    ``MINDESTVORSPRUNG`` greift nur bei *gleicher* Pixelzahl; ein
    einziges Pixel umging ihn vollständig.

    Sichtbar wurde es erst, als die Vorschläge nach Knappheit sortiert
    wurden. Unter 1.159 unsortierten Zeilen stand derselbe Fall schon
    am Vortag und fiel niemandem auf.

    Die Grenze ist eng, weil die Messung es hergibt: Von 1.163
    Vorschlägen lag genau einer unter 1 %; die nächsten bei 3,8 %,
    4,4 % und 5,2 % hatten alle nebenbei das Zehnfache an Daten.
    """

    def test_eine_bildzeile_entscheidet_nicht_ueber_die_pixel(self) -> None:
        links, rechts = _f(607, 1080, 0.090), _f(607, 1079, 0.080)
        text = in_worten(vergleichen(links, rechts), links, rechts)
        self.assertNotIn("mehr Pixel", text)
        self.assertIn("praktisch gleiche Pixel", text)

    def test_darunter_entscheidet_die_dateigroesse(self) -> None:
        """Und dort gilt wieder der Mindestvorsprung."""
        self.assertIs(vergleichen(_f(607, 1080, 0.090), _f(607, 1079, 0.080)),
                      Urteil.LINKS)
        self.assertIs(vergleichen(_f(607, 1080, 0.081), _f(607, 1079, 0.080)),
                      Urteil.UNKLAR)

    def test_vier_prozent_mehr_pixel_zaehlen(self) -> None:
        """Der gemessene Fall 5432×3056 gegen 5332×3000."""
        links, rechts = _f(5432, 3056, 10.17), _f(5332, 3000, 0.88)
        self.assertIs(vergleichen(links, rechts), Urteil.LINKS)
        self.assertIn("mehr Pixel", in_worten(Urteil.LINKS, links, rechts))

    def test_die_haelfte_der_kantenlaenge_erst_recht(self) -> None:
        links, rechts = _f(4096, 3072, 2.0), _f(2048, 1536, 1.0)
        self.assertIn("mehr Pixel", in_worten(Urteil.LINKS, links, rechts))
