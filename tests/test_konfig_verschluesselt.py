"""Ein verschlüsseltes rclone-Konfigurat.

**WOLKENErnte baut hier nichts.** rclone bringt die Verschlüsselung
selbst mit (`rclone config encryption set`); das Programm musste nur
aufhören, im Weg zu stehen. Bis 0.4.6 startete der Dienst mit
``--ask-password=false`` – nötig, weil ein Dienst kein Terminal hat –
und der erste Aufruf platzte dann mit »panic received«.

**Und was es nicht schützt, steht ausdrücklich dabei.** Aus einer
Rückmeldung von außen: *»Wenn jemand physischen Zugriff auf deinen PC
hat, kann er rclone ja so oder so direkt ausführen.«* Das stimmt. Es
geht um die **ruhende Platte** – ein gestohlenes Notebook, eine
ausgemusterte Festplatte, ein Sicherungsband –, und darum, dass ein
Zugangsschlüssel ein *fremdes* Konto öffnet, nicht nur die eigenen
Fotos.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from wolkenernte.rclone import (
    VERSCHLUESSELT,
    Dienst,
    RcloneFehler,
    fassung,
    finden,
    ist_verschluesselt,
)

_PROGRAMM = finden()
_FASSUNG = fassung(_PROGRAMM) if _PROGRAMM else None
ECHTES_RCLONE = _FASSUNG is not None and _FASSUNG.genuegt

KENNWORT = "probe-geheim-123"

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    HAT_QT = True
except ImportError:
    HAT_QT = False


def setUpModule() -> None:
    if HAT_QT:
        QApplication.instance() or QApplication([])


class DieErkennung(unittest.TestCase):
    """An der ersten Zeile, ohne rclone zu starten."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_eine_gewoehnliche_konfiguration(self) -> None:
        pfad = self.tmp / "rclone.conf"
        pfad.write_text("[probe]\ntype = alias\nremote = /tmp\n", "utf-8")
        self.assertFalse(ist_verschluesselt(pfad))

    def test_eine_verschluesselte(self) -> None:
        pfad = self.tmp / "rclone.conf"
        pfad.write_text(f"{VERSCHLUESSELT}\n\nRCLONE_ENCRYPT_V0:\nabc\n",
                        "utf-8")
        self.assertTrue(ist_verschluesselt(pfad))

    def test_eine_datei_die_es_nicht_gibt(self) -> None:
        """Dann gibt es nichts zu entsperren – rclone legt beim ersten
        Zugang eine neue an."""
        self.assertFalse(ist_verschluesselt(self.tmp / "fehlt.conf"))

    def test_ein_ordner_statt_einer_datei(self) -> None:
        self.assertFalse(ist_verschluesselt(self.tmp))

    def test_eine_leere_datei(self) -> None:
        pfad = self.tmp / "leer.conf"
        pfad.touch()
        self.assertFalse(ist_verschluesselt(pfad))


@unittest.skipUnless(ECHTES_RCLONE, "rclone ab 1.75.0 nicht vorhanden")
class GegenEinEchtesRclone(unittest.TestCase):
    """**Gegen das echte rclone, nicht gegen eine Nachbildung.**

    Der Aufbau hängt an Einzelheiten, die sich nur am Original zeigen:
    wie die Datei anfängt, welche Umgebungsvariable rclone liest und
    wann ein falsches Kennwort auffällt. Ein nachgebautes rclone hätte
    all das nach meinen Annahmen getan.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.konf = self.tmp / "rclone.conf"
        subprocess.run(
            [str(_PROGRAMM), "--config", str(self.konf), "config", "create",
             "probe", "alias", f"remote={self.tmp}"],
            capture_output=True, check=True, timeout=60)
        self.assertFalse(ist_verschluesselt(self.konf))

        # rclone fragt zweimal - einmal setzen, einmal bestätigen.
        subprocess.run(
            [str(_PROGRAMM), "--config", str(self.konf),
             "config", "encryption", "set"],
            input=f"{KENNWORT}\n{KENNWORT}\n",
            capture_output=True, text=True, check=True, timeout=60)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rclone_schreibt_die_erwartete_erste_zeile(self) -> None:
        """Woran die Erkennung hängt. Ändert rclone diese Zeile, fällt
        es hier auf und nicht erst beim Anwender."""
        self.assertTrue(ist_verschluesselt(self.konf))
        self.assertEqual(
            self.konf.read_text("utf-8").splitlines()[0], VERSCHLUESSELT)

    def test_mit_kennwort_laeuft_der_dienst(self) -> None:
        with Dienst.starten(
            self.konf, kennwort_holen=lambda: KENNWORT
        ) as dienst:
            self.assertEqual(dienst.rufen("config/listremotes"),
                             {"remotes": ["probe"]})

    def test_ohne_frager_eine_verstaendliche_meldung(self) -> None:
        """Nicht »panic received« aus der Tiefe des ersten Aufrufs."""
        with self.assertRaises(RcloneFehler) as gefangen:
            Dienst.starten(self.konf)
        text = str(gefangen.exception)
        self.assertIn("verschlüsselt", text)
        self.assertNotIn("panic", text)

    def test_abgebrochen_heisst_abgebrochen(self) -> None:
        with self.assertRaises(RcloneFehler) as gefangen:
            Dienst.starten(self.konf, kennwort_holen=lambda: None)
        self.assertIn("Ohne das Kennwort", str(gefangen.exception))

    def test_ein_falsches_kennwort_faellt_beim_start_auf(self) -> None:
        """**Der Kern.** rclone merkt es erst beim ersten Zugriff: Der
        Dienst fährt hoch, wirkt gesund, und irgendwann später platzt
        ein beliebiger Aufruf mit »panic received«. Das liest sich wie
        ein Defekt des Programms."""
        with self.assertRaises(RcloneFehler) as gefangen:
            Dienst.starten(self.konf, kennwort_holen=lambda: "falsch")
        text = str(gefangen.exception)
        self.assertIn("stimmt nicht", text)
        self.assertNotIn("panic", text)

    def test_das_kennwort_steht_nicht_in_der_kommandozeile(self) -> None:
        """**Dieselbe Regel wie beim Kennwort der Schnittstelle.** Unter
        Linux kann jeder Benutzer die Kommandozeile fremder Prozesse in
        ``/proc`` lesen. Ein Kennwort als Argument wäre öffentlich.
        """
        with Dienst.starten(
            self.konf, kennwort_holen=lambda: KENNWORT
        ) as dienst:
            aufruf = Path(f"/proc/{dienst.prozess.pid}/cmdline")
            if not aufruf.exists():          # pragma: no cover
                self.skipTest("kein /proc auf diesem System")
            zeile = aufruf.read_bytes().replace(b"\0", b" ").decode(
                "utf-8", "replace")
        self.assertNotIn(KENNWORT, zeile)
        self.assertIn("--ask-password=false", zeile)

    def test_ein_unverschluesseltes_wird_nicht_gefragt(self) -> None:
        """Wer nichts verschlüsselt hat, soll nie einen Kennwortdialog
        sehen."""
        gefragt = []

        def holen():
            gefragt.append(1)
            return KENNWORT

        offen = self.tmp / "offen.conf"
        subprocess.run(
            [str(_PROGRAMM), "--config", str(offen), "config", "create",
             "zwei", "alias", f"remote={self.tmp}"],
            capture_output=True, check=True, timeout=60)
        with Dienst.starten(offen, kennwort_holen=holen):
            pass
        self.assertEqual(gefragt, [])

    def test_aus_der_umgebung_geht_auch(self) -> None:
        """Für Skripte und die CI: Steht ``RCLONE_CONFIG_PASS`` schon
        da, wird niemand gefragt."""
        gefragt = []
        alt = os.environ.get("RCLONE_CONFIG_PASS")
        os.environ["RCLONE_CONFIG_PASS"] = KENNWORT
        try:
            with Dienst.starten(
                self.konf, kennwort_holen=lambda: gefragt.append(1)
            ) as dienst:
                self.assertEqual(dienst.rufen("config/listremotes"),
                                 {"remotes": ["probe"]})
        finally:
            if alt is None:
                del os.environ["RCLONE_CONFIG_PASS"]
            else:
                os.environ["RCLONE_CONFIG_PASS"] = alt
        self.assertEqual(gefragt, [])


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(not HAT_QT, "ohne PySide6")
class DasMenueFragtNichtNachDemKennwort(unittest.TestCase):
    """Kein Dialog aus ``aboutToShow`` heraus.

    **Das war ein Segmentierungsfehler, kein Schönheitsfehler.** Die
    Untermenüs »Bilder holen aus« und »In der Cloud aufräumen« füllen
    sich beim Aufklappen; dabei wird das Menü geleert und neu gebaut.
    Öffnete man an dieser Stelle den Kennwortdialog, lief eine
    verschachtelte Ereignisschleife an, während Qts Aufklapp-Zeitgeber
    noch auf das geleerte Menü zeigte – und ``internalDelayedPopup``
    stürzte ab, nachdem das *richtige* Kennwort eingegeben war.

    Es traf nur den **ersten** Cloudzugriff nach dem Programmstart;
    danach läuft der Dienst und es wird nicht mehr gefragt. Deshalb
    blieb es von Ende August bis zum 02.12.2026 unbemerkt.
    """

    def setUp(self) -> None:
        self.ordner = Path(tempfile.mkdtemp(prefix="we-menue-"))
        self.konfig = self.ordner / "rclone.conf"
        self.konfig.write_text(VERSCHLUESSELT + "\nabc\n", "utf-8")
        self.archiv = self.ordner / "archiv"
        self.archiv.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.ordner, ignore_errors=True)

    def _fenster(self):
        from wolkenernte.fenster.hauptfenster import Hauptfenster

        fenster = Hauptfenster(self.archiv)
        self.addCleanup(fenster.close)
        return fenster

    def test_aufklappen_fragt_nicht(self) -> None:
        from unittest import mock

        fenster = self._fenster()
        gefragt = []
        with mock.patch("wolkenernte.zugang.konfiguration",
                        return_value=self.konfig), \
             mock.patch.object(fenster, "_kennwort_erfragen",
                               side_effect=lambda: gefragt.append(1)), \
             mock.patch.object(fenster, "_dienst",
                               side_effect=AssertionError(
                                   "_dienst() darf aus dem Menue heraus "
                                   "nicht gerufen werden")):
            fenster.holen_menue.aboutToShow.emit()

        self.assertEqual(gefragt, [], "Kennwortdialog aus aboutToShow")
        aufschriften = [a.text() for a in fenster.holen_menue.actions()]
        self.assertEqual(aufschriften, ["Zugangsdaten entsperren …"])
        self.assertTrue(fenster.holen_menue.actions()[0].isEnabled(),
                        "der Eintrag muss anklickbar sein")

    def test_entsperren_geht_nur_ausserhalb_des_menues(self) -> None:
        """Der Eintrag ruft den Dienst – dann ist das Menü schon zu."""
        from unittest import mock

        fenster = self._fenster()
        with mock.patch("wolkenernte.zugang.konfiguration",
                        return_value=self.konfig):
            fenster.holen_menue.aboutToShow.emit()
            eintrag = fenster.holen_menue.actions()[0]
            with mock.patch.object(fenster, "_dienst",
                                   return_value=None) as dienst:
                eintrag.trigger()
        dienst.assert_called_once()

    def test_offenes_konfigurat_kommt_sofort_an_die_zugaenge(self) -> None:
        """Ohne Verschlüsselung bleibt es beim alten, kürzeren Weg."""
        from unittest import mock

        offen = self.ordner / "offen.conf"
        offen.write_text("[meinewolke]\ntype = webdav\n", "utf-8")
        fenster = self._fenster()

        class Attrappe:
            def remotes(self):
                return ["meinewolke"]

            def art(self, name):
                return "nextcloud"

        with mock.patch("wolkenernte.zugang.konfiguration",
                        return_value=offen), \
             mock.patch.object(fenster, "_dienst", return_value=Attrappe()):
            fenster.holen_menue.aboutToShow.emit()

        aufschriften = [a.text() for a in fenster.holen_menue.actions()]
        self.assertEqual(len(aufschriften), 1)
        self.assertIn("meinewolke", aufschriften[0])


class EinFalschesKennwortWirdVergessen(unittest.TestCase):
    """Sonst scheitert jeder weitere Versuch wortlos genauso.

    Gemerkt wurde das Kennwort bisher **vor** der Prüfung. Wer sich
    vertippte, bekam die Meldung »stimmt nicht« – und danach nie wieder
    einen Dialog, weil der Tippfehler im Speicher stand. Nur ein
    Neustart des Programms half, und nichts sagte das.
    """

    @unittest.skipIf(not HAT_QT, "ohne PySide6")
    def test_nach_fehlschlag_wird_erneut_gefragt(self) -> None:
        import shutil as _shutil
        import tempfile as _tempfile
        from unittest import mock

        from wolkenernte.fenster.hauptfenster import Hauptfenster
        from wolkenernte.rclone import RcloneFehler

        ordner = Path(_tempfile.mkdtemp(prefix="we-kennwort-"))
        self.addCleanup(_shutil.rmtree, ordner, ignore_errors=True)
        konfig = ordner / "rclone.conf"
        konfig.write_text(VERSCHLUESSELT + "\nabc\n", "utf-8")
        archiv = ordner / "archiv"
        archiv.mkdir()

        fenster = Hauptfenster(archiv)
        self.addCleanup(fenster.close)

        # **Über den echten Dialogpfad**, nicht daran vorbei. Ein
        # erster Anlauf ersetzte `_kennwort_erfragen` durch eine
        # Attrappe – und war grün, obwohl der Fehler noch drinstand.
        # Gemerkt wird das Kennwort genau *in* dieser Methode; wer sie
        # austauscht, prüft nichts.
        eingaben = ["falsch", "richtig"]
        gefragt = []

        def getText(*args, **kwargs):
            wort = eingaben.pop(0)
            gefragt.append(wort)
            return wort, True

        def starten(pfad, kennwort_holen=None):
            wort = kennwort_holen()
            if wort != "richtig":
                raise RcloneFehler("Das Kennwort für rclone.conf stimmt nicht.")

            class Laeuft:
                def beenden(self):
                    pass
            return Laeuft()

        with mock.patch("wolkenernte.zugang.konfiguration",
                        return_value=konfig), \
             mock.patch("wolkenernte.rclone.Dienst.starten",
                        side_effect=starten), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        side_effect=getText), \
             mock.patch("wolkenernte.fenster.hauptfenster.QMessageBox.warning"):
            self.assertIsNone(fenster._dienst())
            self.assertIsNone(getattr(fenster, "_konfigkennwort", None),
                              "ein falsches Kennwort blieb im Speicher")
            self.assertIsNotNone(fenster._dienst())

        self.assertEqual(gefragt, ["falsch", "richtig"],
                         "nach dem Fehlschlag wurde nicht erneut gefragt")
        self.assertEqual(fenster._konfigkennwort, "richtig")
