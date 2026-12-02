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
    **veröffentlichten** Quellarchiv baut.

    **Darum wird nicht auf Gleichheit geprüft.** Zwischen dem
    Versionssprung und der Veröffentlichung hinkt das AUR-Paket
    notwendig hinterher: `nachziehen.py` rechnet die Prüfsumme aus dem
    Quellarchiv, und das gibt es vor dem Release nicht. Ein Test auf
    Gleichheit wäre in genau diesem Fenster rot – also immer dann, wenn
    man gerade eine Fassung fertig macht. Er schlug prompt beim ersten
    Versuch zu, am Tag seiner Entstehung.

    Was wirklich gelten muss: Das AUR-Paket darf **nie eine Fassung
    behaupten, die es nicht gibt**.
    """

    @staticmethod
    def _zahlen(fassung: str) -> tuple[int, ...]:
        return tuple(int(teil) for teil in fassung.split("."))

    def _aur_pkgver(self) -> str:
        import re

        inhalt = (VERPACKEN / "aur" / "PKGBUILD").read_text("utf-8")
        treffer = re.search(r"^pkgver=(.+)$", inhalt, re.M)
        self.assertIsNotNone(treffer, "pkgver= steht nicht im AUR-PKGBUILD")
        return treffer.group(1).strip()

    def test_aur_ist_nie_voraus(self) -> None:
        from wolkenernte import __version__

        self.assertLessEqual(
            self._zahlen(self._aur_pkgver()), self._zahlen(__version__),
            "Das AUR-Paket nennt eine Fassung, die es nicht gibt")

    def test_aur_haengt_hoechstens_eine_fassung_zurueck(self) -> None:
        """Sonst bleibt es über Fassungen hinweg liegen – wie bei MailBurg."""
        from wolkenernte import __version__

        aur, jetzt = self._zahlen(self._aur_pkgver()), self._zahlen(__version__)
        if aur == jetzt:
            return
        self.assertEqual(aur[:2], jetzt[:2],
                         "AUR-Paket hängt mehr als eine Fassung zurück – "
                         "verpacken/aur/nachziehen.py laufen lassen")
        self.assertGreaterEqual(
            aur[2] + 1, jetzt[2],
            "AUR-Paket hängt mehr als eine Fassung zurück – "
            "verpacken/aur/nachziehen.py laufen lassen")

    def test_die_pruefsumme_steht_dabei(self) -> None:
        """Ein PKGBUILD mit SKIP lädt ungeprüft herunter."""
        inhalt = (VERPACKEN / "aur" / "PKGBUILD").read_text("utf-8")
        self.assertIn("sha256sums=", inhalt)
        self.assertNotIn("SKIP", inhalt)
