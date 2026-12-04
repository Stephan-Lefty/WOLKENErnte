"""Der Einstieg von der Kommandozeile.

    wolkenernte anbieter
    wolkenernte rclone
    wolkenernte zugang
    wolkenernte fenster     <Archiv>
    wolkenernte ernten   <Archiv> <Quelle> [<Quelle> ...]

Eine Quelle ist ein Ordner, ein Ordner voller Takeout-ZIP-Dateien oder
ein Wolkenzugang in rclones Schreibweise – ``meinewolke:Fotos/2024``.
    wolkenernte erfassen <Archiv> <Quelle> [<Quelle> ...]
    wolkenernte pruefen  <Archiv> <Quelle> [<Quelle> ...]
    wolkenernte bestand  <Archiv>

**Die Reihenfolge ist keine Geschmackssache.** Erst ``ernten`` – die
Bilder ins Archiv. Dann ``erfassen`` – Orte, Titel und Alben in die
Datenbank, denn die stehen nur in den Quellen. Dann ``pruefen`` – der
Nachweis, dass wirklich alles angekommen ist. **Und erst danach darf
eine Quelle gelöscht werden**, von Hand und mit Bedacht.

    wolkenernte doppelt     <Archiv>
    wolkenernte oberflaeche <Archiv>

Die Oberfläche läuft im Browser: ``oberflaeche`` startet einen Dienst,
der ausschließlich auf diesem Rechner erreichbar ist, und öffnet ihn.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .anbieter import ANBIETER, Weg


def _ja_nein(wert: bool) -> str:
    return "ja " if wert else "nein"


def _umbrechen(text: str, breite: int) -> list[str]:
    """Fließtext auf Zeilenlänge umbrechen.

    Von Hand statt mit ``textwrap``: Der Hinweistext enthält Anführungs-
    zeichen und Halbgeviertstriche, und ``textwrap`` bricht davor
    gelegentlich unschön um.
    """
    zeilen: list[str] = []
    zeile = ""
    for wort in text.split():
        if zeile and len(zeile) + 1 + len(wort) > breite:
            zeilen.append(zeile)
            zeile = wort
        else:
            zeile = f"{zeile} {wort}".strip()
    if zeile:
        zeilen.append(zeile)
    return zeilen


def anbieter_zeigen() -> int:
    """Die Anbietertabelle ausgeben – ungeschönt."""
    print(f"WOLKENErnte {__version__} – was bei welchem Anbieter geht\n")

    breite = max(len(a.name) for a in ANBIETER)
    print(f"{'Anbieter':<{breite}}  sehen holen löschen")
    print("-" * (breite + 20))
    for a in ANBIETER:
        print(f"{a.name:<{breite}}  {_ja_nein(a.auflisten):<5} "
              f"{_ja_nein(a.laden):<5} {_ja_nein(a.loeschen)}")

    print("\nWas dabei zu beachten ist:\n")
    for a in ANBIETER:
        if a.weg is Weg.RCLONE and a.vollstaendig and not a.hinweis:
            continue
        print(f"  {a.name}")
        for zeile in _umbrechen(a.hinweis, 68):
            print(f"    {zeile}")
        print()
    return 0


def bestand_zeigen(archiv: Path) -> int:
    """Was in der Datenbank neben dem Archiv steht."""
    from .bestand import ORT, Bestand

    if not (archiv / ORT).exists():
        print(f"Keine Datenbank in {archiv}.")
        print("Erst »wolkenernte erfassen« laufen lassen.")
        return 1

    with Bestand(archiv) as bestand:
        zahlen = bestand.zahlen()
        print(f"Archiv: {archiv}\n")
        print(f"  Bilder und Videos : {zahlen.bilder:6}")
        print(f"  mit Aufnahmedatum : {zahlen.mit_datum:6}")
        print(f"  mit Ortsangabe    : {zahlen.mit_ort:6}")
        print(f"  als Favorit       : {zahlen.favoriten:6}")
        print(f"  Alben             : {zahlen.alben:6}")
        print(f"  Fundorte           : {zahlen.fundorte:6}")

        alben = bestand.alben()
        if alben:
            print("\n  Die größten Alben:")
            for name, anzahl in alben[:15]:
                print(f"    {anzahl:>5}  {name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    zerleger = argparse.ArgumentParser(
        prog="wolkenernte",
        description="Bilder und Videos aus den Wolken holen und dort aufräumen.",
    )
    zerleger.add_argument(
        "--fassung", action="version", version=f"WOLKENErnte {__version__}"
    )
    unter = zerleger.add_subparsers(dest="befehl")

    unter.add_parser("anbieter", help="zeigen, was wo möglich ist")
    unter.add_parser("rclone", help="nachsehen, ob rclone bereit ist")
    unter.add_parser("neuigkeiten",
                     help="bei GitHub nachfragen, ob es eine neuere Fassung "
                          "gibt – der einzige Netzaufruf des Programms")

    # **Der Probelauf ist die Vorgabe, nicht das Kopieren.** Dieselbe
    # Vorsicht wie beim Aufräumen in der Wolke: Wer schreibt, überschreibt
    # im Ziel - und soll vorher gesehen haben, was.
    p = unter.add_parser(
        "sichern",
        help="das Archiv auf eine zweite Platte kopieren (freiwillig)")
    p.add_argument("archiv", type=Path)
    p.add_argument("ziel", type=Path, help="Ordner für die Sicherung")
    p.add_argument("--wirklich", action="store_true",
                   help="wirklich kopieren statt nur zu zeigen, was wäre")

    p = unter.add_parser("zugang", help="Zugänge zu Wolkenspeichern verwalten")
    zugaenge = p.add_subparsers(dest="zugangsbefehl")
    q = zugaenge.add_parser("nextcloud", help="einen Nextcloud-Zugang anlegen")
    q.add_argument("name", help="wie der Zugang heißen soll")
    q.add_argument("adresse", help="https://wolke.example")
    q.add_argument("benutzer")
    q = zugaenge.add_parser("neu", help="Zugang beliebiger Art, mit Rückfragen")
    q.add_argument("art", help="dropbox, onedrive, pcloud, protondrive, …")
    q.add_argument("name")
    q = zugaenge.add_parser(
        "anmelden",
        help="die Anmeldung eines Zugangs erneuern (abgelaufenes Token)")
    q.add_argument("name", help="der Zugang, etwa drive")
    q = zugaenge.add_parser(
        "loeschen",
        help="einen Zugang entfernen (in der Wolke wird nichts gelöscht)")
    q.add_argument("name", help="der Zugang, etwa drive")
    q.add_argument("--ohne-rueckfrage", action="store_true",
                   help="nicht nachfragen – für Skripte")

    p = unter.add_parser("ernten", help="Bilder aus Quellen ins Archiv holen")
    p.add_argument("archiv", type=Path)
    # **Nicht als Path.** Eine Quelle kann auch ein Wolkenzugang sein,
    # etwa "meinewolke:Fotos/2024" - das ist rclones Schreibweise und
    # kein Dateipfad.
    p.add_argument("quelle", nargs="+")

    p = unter.add_parser(
        "erfassen", help="Orte, Titel, Alben und Fundorte in die Datenbank "
        "schreiben"
    )
    p.add_argument("archiv", type=Path)
    # **Nicht als Path.** Eine Quelle kann auch ein Cloudzugang sein.
    # Bei Clouds wiegt dieser Schritt schwerer als bei einem Ordner:
    # Nach dem Aufräumen ist die Cloud leer, und was hier nicht
    # festgehalten wurde, ist endgültig weg.
    #
    # **Und keine Quelle ist auch eine Angabe:** Dann wird nur das
    # Archiv selbst eingelesen. Das braucht, wer Bilder von Hand
    # hineingelegt hat - ohne Datenbankzeile bekommen sie kein
    # Schlagwort.
    p.add_argument("quelle", nargs="*")

    p = unter.add_parser(
        "pruefen", help="nachweisen, dass alles im Archiv angekommen ist"
    )
    p.add_argument("archiv", type=Path)
    p.add_argument("quelle", nargs="+")

    p = unter.add_parser(
        "aufraeumen", help="in der Wolke löschen, was im Archiv liegt"
    )
    p.add_argument("archiv", type=Path)
    p.add_argument("zugang", help="etwa meinewolke:Fotos")
    p.add_argument("--wirklich", action="store_true",
                   help="tatsächlich löschen statt nur zu zählen")
    p.add_argument("--ohne-unterordner", action="store_true",
                   help="nur in genau diesem Ordner aufräumen")
    # **Ein eigener Schalter, nicht nebenbei.** Ordner sind eine andere
    # Art von Löschen als Dateien: In einem kann etwas liegen, das
    # WOLKENErnte absichtlich nie anfasst. rclone lehnt nicht leere
    # Ordner zwar von sich aus ab - aber wer den genannten Ordner
    # danach vermisst, soll ihn selbst angefordert haben.
    p.add_argument("--leere-ordner", action="store_true",
                   help="danach die leer gewordenen Ordner entfernen, "
                        "einschließlich des genannten")

    p = unter.add_parser(
        "verschlagworten", help="Schlagwörter vergeben und in die Datenbank "
        "schreiben"
    )
    p.add_argument("archiv", type=Path)
    p.add_argument("--ohne-bilderkennung", action="store_true",
                   help="nur Datum, Dateiname und Bildmaße – geht in Sekunden")
    p.add_argument("--alle", action="store_true",
                   help="auch die schon verschlagworteten neu bewerten "
                        "(nach einer Änderung an der Begriffsliste)")

    p = unter.add_parser(
        "handy", help="Bilder von einem angeschlossenen Handy holen")
    p.add_argument("archiv", type=Path)
    p.add_argument("--holen", action="store_true",
                   help="tatsächlich übernehmen statt nur zu vergleichen")

    p = unter.add_parser(
        "fassungen",
        help="schlechtere Fassungen derselben Aufnahme wegräumen "
             "(nach .wolkenernte/abgelegt, nichts wird gelöscht)")
    p.add_argument("archiv", type=Path)
    p.add_argument("--wirklich", action="store_true",
                   help="tatsächlich ablegen statt nur zu zählen")
    p.add_argument("--zurueck", action="store_true",
                   help="alles Abgelegte wieder an seinen Platz holen")
    p.add_argument("--ansehen", action="store_true",
                   help="die Entscheidungen durchblättern, knappste zuerst "
                        "(braucht PySide6)")

    p = unter.add_parser(
        "datum", help="fehlende Aufnahmedaten aus dem Bild nachtragen "
        "(bis 0.5.2 las erfassen nur Googles JSON-Dateien)"
    )
    p.add_argument("archiv", type=Path)
    p.add_argument("--wirklich", action="store_true",
                   help="tatsächlich eintragen statt nur zu zählen")
    p.add_argument("--auch-dateinamen", action="store_true",
                   help="wo kein EXIF steht, das Datum aus dem Dateinamen "
                        "lesen (IMG_20240508_…) – das schwächere Zeichen")

    p = unter.add_parser(
        "uhrzeit", help="die EXIF-Uhrzeit in einem alten Archiv nachrechnen "
        "(bis 0.4.1 als UTC gelesen statt als Ortszeit)"
    )
    p.add_argument("archiv", type=Path)
    p.add_argument("--wirklich", action="store_true",
                   help="tatsächlich richtigstellen statt nur zu zählen")
    p.add_argument("--zurueck", action="store_true",
                   help="den zuletzt protokollierten Lauf aufheben")

    p = unter.add_parser("bestand", help="zeigen, was in der Datenbank steht")
    p.add_argument("archiv", type=Path)

    p = unter.add_parser("doppelt", help="ähnliche Bilder im Archiv finden")
    p.add_argument("archiv", type=Path)

    p = unter.add_parser("fenster", help="Archiv als Fensteranwendung durchsehen")
    p.add_argument("archiv", type=Path, nargs="?")

    p = unter.add_parser("oberflaeche", help="Archiv im Browser durchsehen")
    # Ohne Angabe das zuletzt benutzte Archiv: Der Menüeintrag im
    # Anwendungsmenü kann keinen Pfad kennen.
    p.add_argument("archiv", type=Path, nargs="?")
    p.add_argument("--port", type=int, default=0,
                   help="feste Portnummer statt einer freien vom System")
    p.add_argument("--kein-browser", action="store_true",
                   help="Browser nicht selbst öffnen")

    werte = zerleger.parse_args(argv)

    if werte.befehl in (None, "anbieter"):
        return anbieter_zeigen()

    if werte.befehl == "rclone":
        from .rclone import bericht
        return bericht()

    if werte.befehl == "neuigkeiten":
        from .neuigkeiten import bericht
        return bericht()

    if werte.befehl == "sichern":
        from .sicherung import SicherungFehler, bericht
        try:
            return bericht(werte.archiv, werte.ziel,
                           wirklich=werte.wirklich)
        except SicherungFehler as fehler:
            print(fehler)
            return 1

    if werte.befehl == "zugang":
        from .zugang import (
            anlegen,
            loeschen,
            neu_anmelden,
            nextcloud_anlegen,
            zeigen,
        )
        if werte.zugangsbefehl == "nextcloud":
            return nextcloud_anlegen(werte.name, werte.adresse, werte.benutzer)
        if werte.zugangsbefehl == "neu":
            return anlegen(werte.art, werte.name)
        if werte.zugangsbefehl == "anmelden":
            return neu_anmelden(werte.name)
        if werte.zugangsbefehl == "loeschen":
            return loeschen(werte.name,
                            ohne_rueckfrage=werte.ohne_rueckfrage)
        return zeigen()

    archiv = werte.archiv.expanduser() if werte.archiv else None
    if archiv is None:
        from .einstellungen import letztes_archiv
        archiv = letztes_archiv()
        # Die Fensteranwendung fragt selbst nach - im Dialog, nicht im
        # Terminal, das beim Start aus dem Menü niemand sieht.
        if archiv is None and werte.befehl == "fenster":
            from .fenster import starten
            return starten(None)
        if archiv is None:
            print("Kein Archiv angegeben, und es ist keines vermerkt.\n")
            print("Beim ersten Mal den Ordner mit angeben:")
            print("  wolkenernte oberflaeche ~/Bilder/WOLKENErnte\n")
            print("Danach merkt sich das Programm ihn.")
            return 1
        print(f"Zuletzt benutztes Archiv: {archiv}")

    if werte.befehl == "aufraeumen":
        from .aufraeumen import bericht
        return bericht(archiv, werte.zugang, wirklich=werte.wirklich,
                       mit_unterordnern=not werte.ohne_unterordner,
                       leere_ordner=werte.leere_ordner)

    if werte.befehl == "verschlagworten":
        from .verschlagworten import bericht
        return bericht(archiv,
                       mit_bilderkennung=not werte.ohne_bilderkennung,
                       nur_fehlende=not werte.alle)

    if werte.befehl == "handy":
        from .handy import bericht as handy_bericht
        return handy_bericht(archiv, holen=werte.holen)

    if werte.befehl == "fassungen":
        from .bereinigen import bericht as fassungen_bericht
        return fassungen_bericht(archiv, wirklich=werte.wirklich,
                                 rueckgaengig=werte.zurueck,
                                 ansehen=werte.ansehen)

    if werte.befehl == "datum":
        from .datum import bericht as datum_bericht
        return datum_bericht(archiv, wirklich=werte.wirklich,
                             auch_dateinamen=werte.auch_dateinamen)

    if werte.befehl == "uhrzeit":
        from .uhrzeit import bericht
        return bericht(archiv, wirklich=werte.wirklich,
                       rueckgaengig=werte.zurueck)

    if werte.befehl == "bestand":
        return bestand_zeigen(archiv)

    if werte.befehl == "doppelt":
        from .doppelgaenger import bericht
        return bericht(archiv)

    if werte.befehl == "fenster":
        from .einstellungen import archiv_merken
        from .fenster import starten
        if archiv.is_dir():
            archiv_merken(archiv)
        return starten(archiv)

    if werte.befehl == "oberflaeche":
        from .einstellungen import archiv_merken
        from .web.dienst import starten
        if archiv.is_dir():
            archiv_merken(archiv)
        return starten(archiv, port=werte.port, browser=not werte.kein_browser)

    from .ernten import ist_wolke

    quellen: list = []
    for angabe in werte.quelle:
        if isinstance(angabe, str) and ist_wolke(angabe):
            # Ob es den Zugang gibt, weiß erst rclone.
            quellen.append(angabe)
            continue
        pfad = Path(angabe).expanduser()
        if not pfad.exists():
            print(f"Quelle gibt es nicht: {pfad}")
            return 1
        quellen.append(pfad)

    if werte.befehl == "ernten":
        from .ernten import ernten
        return ernten(archiv, quellen)
    if werte.befehl == "erfassen":
        from .erfassung import erfassen
        return erfassen(archiv, quellen)
    if werte.befehl == "pruefen":
        from .nachweis import pruefen
        return pruefen(archiv, quellen)

    zerleger.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
