"""Was jedes Paket mitbringen muss.

**Es gibt drei Paketbauer, und sie laufen auseinander.** Der lokale
Arch-Bauer (`verpacken/arch/PKGBUILD`), das AUR-Paket
(`verpacken/aur/PKGBUILD`) und der Debian-Bauer
(`verpacken/debian/deb-bauen.py`) beschreiben dieselbe Installation
dreimal – wer eine Datei hinzufügt, muss an drei Stellen daran denken.

Aufgefallen beim Probebauen zu 0.5.2: Dem AUR-Paket fehlte die
AppStream-Datei. Zwei Fassungen zuvor war 0.5.1 ausdrücklich dafür
angetreten, das Programm in der Software-Verwaltung sichtbar zu machen –
wer aus dem AUR installierte, bekam es trotzdem nicht, und nichts
schlug fehl. Ein gebautes Paket sieht niemand von innen an.

Diese Tests lesen die Rezepte, nicht die gebauten Pakete: Sie sollen
auch dort laufen, wo weder `makepkg` noch `dpkg-deb` vorhanden ist.
"""

from __future__ import annotations

import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
VERPACKEN = WURZEL / "verpacken"

# Die Rezepte, und wie sie in einer Fehlermeldung heißen sollen.
REZEPTE = {
    "Arch (lokal)": VERPACKEN / "arch" / "PKGBUILD",
    "AUR": VERPACKEN / "aur" / "PKGBUILD",
    "Debian": VERPACKEN / "debian" / "deb-bauen.py",
}

# Was in jedem Paket liegen muss, und warum.
PFLICHT = {
    "de.stephanlefty.WOLKENErnte.metainfo.xml":
        "ohne AppStream kennt die Software-Verwaltung das Programm nicht",
    "wolkenernte.desktop":
        "ohne .desktop steht es in keinem Anwendungsmenü",
}


class DieVorlagenLiegenDa(unittest.TestCase):
    """Erst die Dateien selbst – ein Rezept kann nichts einpacken, was fehlt."""

    def test_alle_vorlagen_vorhanden(self) -> None:
        for name in PFLICHT:
            with self.subTest(datei=name):
                self.assertTrue((VERPACKEN / name).is_file(),
                                f"verpacken/{name} fehlt")

    def test_appstream_ist_lesbares_xml(self) -> None:
        """Eine kaputte Datei wird von den Verwaltungen stillschweigend
        übergangen – der Fehler sieht dann aus wie ein fehlendes Paket.
        """
        from xml.etree import ElementTree

        datei = VERPACKEN / "de.stephanlefty.WOLKENErnte.metainfo.xml"
        baum = ElementTree.parse(datei)
        self.assertEqual(baum.getroot().tag, "component")
        kennung = baum.getroot().findtext("id")
        self.assertEqual(kennung, "de.stephanlefty.WOLKENErnte",
                         "die Kennung muss zum Dateinamen passen")


class JedesRezeptPacktDasPflichtzeugEin(unittest.TestCase):
    """Der Test, der den AUR-Fehler gefunden hätte.

    Geprüft wird, dass der **Dateiname** im Rezept vorkommt. Das ist
    grob – es beweist nicht, dass das Ziel stimmt. Es beweist aber, dass
    jemand an die Datei gedacht hat, und genau das war das Versäumnis.
    """

    def test_jedes_rezept_nennt_jede_pflichtdatei(self) -> None:
        for bauer, pfad in REZEPTE.items():
            inhalt = pfad.read_text("utf-8")
            for datei, warum in PFLICHT.items():
                with self.subTest(bauer=bauer, datei=datei):
                    self.assertIn(
                        datei, inhalt,
                        f"{bauer} packt {datei} nicht ein – {warum}")

    def test_alle_rezepte_sind_da(self) -> None:
        for bauer, pfad in REZEPTE.items():
            with self.subTest(bauer=bauer):
                self.assertTrue(pfad.is_file(), f"{bauer}: {pfad} fehlt")


class DieFassungStehtNurAnEinerStelle(unittest.TestCase):
    """Bei MailBurg blieb eine zweite Stelle auf 0.1.0 stehen.

    `pkgver()` im Arch-Bauer liest sie aus `__init__.py`; der AUR-Bauer
    muss sie dagegen fest hineinschreiben, weil er aus einem
    veröffentlichten Quellarchiv baut – `nachziehen.py` setzt sie. Dieser
    Test fängt nur, dass die beiden Zahlen gleich bleiben.
    """

    def test_aur_pkgver_passt_zur_programmfassung(self) -> None:
        import re

        from wolkenernte import __version__

        inhalt = (VERPACKEN / "aur" / "PKGBUILD").read_text("utf-8")
        treffer = re.search(r"^pkgver=(.+)$", inhalt, re.M)
        self.assertIsNotNone(treffer, "pkgver= steht nicht im AUR-PKGBUILD")
        self.assertEqual(
            treffer.group(1).strip(), __version__,
            "AUR-PKGBUILD und wolkenernte/__init__.py sind auseinander – "
            "verpacken/aur/nachziehen.py laufen lassen")
