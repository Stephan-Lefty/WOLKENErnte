"""Der Zugangsdialog im Terminal.

**Er war englisch und nannte innere Bezeichnungen.** Eine Zeile wie
`config_is_local [True]:` sagt weder, worum es geht, noch was die
Eingabetaste tut – und sie stammt aus rclones Innenleben, nicht aus
WOLKENErnte. Am 02.12.2026 beim Erneuern eines Google-Zugangs
aufgefallen.

Die Übersetzungen stehen in ``einrichten.UEBERSETZT`` und sind **an
einem laufenden rclone beobachtet**, nicht aus der Doku abgeschrieben.
"""

from __future__ import annotations

import unittest



class DerDialogSprichtDeutsch(unittest.TestCase):
    """Was rclone fragt, soll auf Deutsch dastehen.

    **Nur, was wirklich vorkommt.** Jeder Eintrag in ``UEBERSETZT`` ist
    an einem laufenden rclone beobachtet; ein halb übersetzter Dialog
    wäre schlimmer als ein englischer, weil dann niemand mehr weiß,
    wessen Worte er liest. Dieser Test hält beides fest: dass die
    bekannten übersetzt sind **und** dass unbekannte unangetastet
    durchgereicht werden.
    """

    def test_bekannte_fragen_sind_deutsch(self) -> None:
        from wolkenernte.einrichten import Frage

        frage = Frage.aus_antwort({
            "Name": "config_is_local",
            "Help": "Use web browser to automatically authenticate rclone?",
            "Type": "bool"})
        self.assertIn("Browser auf diesem Rechner", frage.hilfe)
        self.assertNotIn("Use web browser", frage.hilfe)

    def test_unbekannte_bleiben_englisch(self) -> None:
        from wolkenernte.einrichten import Frage

        frage = Frage.aus_antwort({"Name": "url", "Help": "URL of the host"})
        self.assertEqual(frage.hilfe, "URL of the host")

    def test_adressen_bleiben_in_den_texten(self) -> None:
        """Sie sind das, was jemand in eine Suchmaschine tippt."""
        from wolkenernte.einrichten import UEBERSETZT

        self.assertIn("rclone.org", UEBERSETZT["config_shared_client_id"])
        self.assertIn("rclone.org", UEBERSETZT["config_token"])


class JaUndNeinStattTrueUndFalse(unittest.TestCase):
    """Die Eingabezeile zeigte `config_is_local [True]:`.

    Zwei Dinge daran waren falsch: `config_is_local` ist rclones innere
    Bezeichnung und geht niemanden etwas an, und `[True]` sagt nicht,
    was die Eingabetaste tut. Jetzt steht dort `[J/n]`.
    """

    def _fragen(self, vorgabe: str, eingaben: list[str]) -> str | None:
        from unittest import mock

        from wolkenernte.einrichten import Frage
        from wolkenernte.zugang import _ja_nein

        frage = Frage(name="config_is_local", art="bool", vorgabe=vorgabe)
        with mock.patch("builtins.input", side_effect=eingaben):
            return _ja_nein(frage)

    def test_eingabetaste_nimmt_die_vorgabe(self) -> None:
        self.assertEqual(self._fragen("True", [""]), "true")
        self.assertEqual(self._fragen("False", [""]), "false")

    def test_deutsch_und_englisch_werden_verstanden(self) -> None:
        for eingabe in ("j", "ja", "J", "y", "yes", "true"):
            with self.subTest(eingabe=eingabe):
                self.assertEqual(self._fragen("False", [eingabe]), "true")
        for eingabe in ("n", "nein", "N", "no", "false"):
            with self.subTest(eingabe=eingabe):
                self.assertEqual(self._fragen("True", [eingabe]), "false")

    def test_unsinn_fuehrt_zur_wiederholung(self) -> None:
        """Nicht stillschweigend als »nein« werten."""
        from unittest import mock

        with mock.patch("builtins.print") as gedruckt:
            self.assertEqual(self._fragen("True", ["vielleicht", "n"]),
                             "false")
        gesagt = " ".join(str(a) for ruf in gedruckt.call_args_list
                          for a in ruf[0])
        self.assertIn("»j« oder »n«", gesagt)

    def test_die_vorgabe_steht_gross(self) -> None:
        from unittest import mock

        from wolkenernte.einrichten import Frage
        from wolkenernte.zugang import _ja_nein

        for vorgabe, erwartet in (("True", "[J/n]"), ("False", "[j/N]")):
            with self.subTest(vorgabe=vorgabe):
                frage = Frage(name="x", art="bool", vorgabe=vorgabe)
                with mock.patch("builtins.input", return_value="") as eingabe:
                    _ja_nein(frage)
                self.assertIn(erwartet, eingabe.call_args[0][0])

    def test_der_innere_name_steht_nirgends(self) -> None:
        """`config_is_local` sah aus wie die Frage selbst."""
        from unittest import mock

        from wolkenernte.einrichten import Frage
        from wolkenernte.zugang import _antworten

        frage = Frage(name="config_is_local", art="bool", vorgabe="True",
                      hilfe="Soll der Browser geöffnet werden?")
        with mock.patch("builtins.input", return_value="") as eingabe, \
             mock.patch("builtins.print") as gedruckt:
            _antworten(frage)
        gezeigt = (eingabe.call_args[0][0]
                   + " ".join(str(a) for ruf in gedruckt.call_args_list
                              for a in ruf[0]))
        self.assertNotIn("config_is_local", gezeigt)


class DerRohtextBleibtAmFehler(unittest.TestCase):
    """Ein Ratschlag, der im Kreis führt, ist keiner.

    Die Meldung zu einem abgelaufenen Token empfiehlt »wolkenernte
    zugang anmelden«. Wer gerade genau das ausführt, soll das nicht
    lesen – deshalb trägt die Ausnahme den unveränderten Text mit.
    """

    def test_roh_ist_ohne_ratschlag(self) -> None:
        from pathlib import Path

        from wolkenernte.rclone import Dienst, RcloneFehler

        dienst = Dienst.__new__(Dienst)
        dienst.konfiguration = Path("/x/rclone.conf")
        grund = 'empty token found - please run "rclone config reconnect d:"'
        fehler = RcloneFehler(
            dienst._verstaendlich("operations/list", grund),
            f"operations/list: {grund}")
        self.assertIn("wolkenernte zugang anmelden", str(fehler))
        self.assertNotIn("wolkenernte zugang anmelden", fehler.roh)
        self.assertIn(grund, fehler.roh)

    def test_ohne_zweites_argument_ist_roh_gleich_text(self) -> None:
        from wolkenernte.rclone import RcloneFehler

        fehler = RcloneFehler("schlicht daneben")
        self.assertEqual(fehler.roh, "schlicht daneben")
