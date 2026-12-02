"""Zugänge einrichten und ansehen – von der Kommandozeile aus.

    wolkenernte zugang
    wolkenernte zugang nextcloud <Name> <Adresse> <Benutzer>

Die Zugangsdaten landen in ``~/.config/wolkenernte/rclone.conf`` –
**nicht** in der Konfiguration, die der Anwender vielleicht selbst für
rclone pflegt. Wer WOLKENErnte wieder loswird, nimmt diese eine Datei
mit; und was das Programm anlegt, kann es nicht versehentlich in
fremden Einstellungen anrichten.
"""

from __future__ import annotations

import getpass
from pathlib import Path

from .anbieter import NACH_KENNUNG
from .einrichten import (
    Abbruch,
    Frage,
    NameVergeben,
    einrichten,
    freier_name,
    nextcloud,
)
from .einstellungen import ordner as einstellungsordner
from .rclone import Dienst, RcloneFehler


def konfiguration() -> Path:
    """Wo WOLKENErnte die Zugangsdaten für rclone ablegt."""
    return einstellungsordner() / "rclone.conf"


#: Das Kennwort des verschlüsselten Konfigurats, einmal je Programmlauf.
#:
#: **Einmal, nicht einmal je Dienststart.** Ein Erntelauf startet den
#: Dienst mehrfach – erst zum Auflisten, dann zum Holen. Wer dabei
#: dreimal dasselbe Kennwort eintippen muss, schaltet die
#: Verschlüsselung wieder ab, und dann ist nichts gewonnen.
_gemerktes_kennwort: str | None = None


def kennwort_vom_terminal() -> str | None:
    """Nach dem Kennwort fragen – als ``kennwort_holen`` zu übergeben.

    Gibt ``None`` zurück, wenn abgebrochen wurde; dann bricht auch der
    Start ab, statt in eine unverständliche Meldung zu laufen.
    """
    global _gemerktes_kennwort

    if _gemerktes_kennwort:
        return _gemerktes_kennwort
    # **Durchdrücken vor dem Fragen.** `getpass` schreibt seine
    # Aufforderung am Puffer von `stdout` vorbei; ohne `flush` erschien
    # der Hinweis *nach* dem »Kennwort:«, sobald die Ausgabe irgendwo
    # hineingeleitet wurde. Am Terminal fiel es nicht auf – in einem
    # Protokoll steht die Erklärung dann hinter der Frage.
    print("\nDie Zugangsdaten sind verschlüsselt.", flush=True)
    try:
        eingabe = getpass.getpass("  Kennwort: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    _gemerktes_kennwort = eingabe or None
    return _gemerktes_kennwort


# Was »true« und »false« im Terminal heißen sollen. rclone erwartet die
# englischen Werte zurück; sie dem Anwender hinzuhalten ist etwas
# anderes, als sie zu verlangen.
JA = ("j", "ja", "y", "yes", "true", "1")
NEIN = ("n", "nein", "no", "false", "0")


def _ja_nein(frage: Frage) -> str | None:
    """Eine Ja-Nein-Frage stellen und »true«/«false« zurückgeben.

    **Die Vorgabe steht groß.** `[J/n]` sagt ohne weiteres Wort, was
    die Eingabetaste tut – eine Zeile `config_is_local [True]:` sagt es
    nicht, und sie verrät obendrein einen Namen, der niemanden angeht.
    """
    vorgabe_ja = str(frage.vorgabe).lower() in ("true", "1", "ja")
    muster = "[J/n]" if vorgabe_ja else "[j/N]"
    while True:
        try:
            eingabe = input(f"  {muster}: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return None
        if not eingabe:
            return "true" if vorgabe_ja else "false"
        if eingabe in JA:
            return "true"
        if eingabe in NEIN:
            return "false"
        print("  Bitte »j« oder »n«.")


def _antworten(frage: Frage) -> str | None:
    """Eine Rückfrage von rclone im Terminal stellen.

    **Der Name der Einstellung wird nicht gezeigt.** `config_is_local`
    ist rclones innere Bezeichnung; sie steht für nichts, was der
    Anwender entscheiden soll, und sie sah in der Eingabezeile aus wie
    die Frage selbst. Gezeigt wird der Hilfetext – auf Deutsch, soweit
    wir ihn haben (siehe ``einrichten.UEBERSETZT``).
    """
    print()
    if frage.fehler:
        print(f"  ! {frage.fehler}")
    if frage.hilfe:
        for zeile in frage.hilfe.splitlines()[:8]:
            print(f"  {zeile}")

    if frage.art == "bool":
        return _ja_nein(frage)

    if frage.auswahl:
        print(f"  Möglich: {', '.join(frage.auswahl)}")

    hinweis = "  Antwort"
    if frage.vorgabe:
        hinweis += f" [{frage.vorgabe}]"
    hinweis += ": "

    try:
        eingabe = (getpass.getpass(hinweis) if frage.geheim
                   else input(hinweis)).strip()
    except (EOFError, KeyboardInterrupt):
        return None

    if not eingabe and frage.vorgabe:
        return frage.vorgabe
    if not eingabe and frage.pflicht:
        print("  (Pflichtangabe)")
        return _antworten(frage)
    return eingabe


def zeigen() -> int:
    """Die eingerichteten Zugänge auflisten."""
    pfad = konfiguration()
    if not pfad.exists():
        print("Noch kein Zugang eingerichtet.\n")
        print("Nextcloud einrichten:")
        print("  wolkenernte zugang nextcloud meinewolke "
              "https://wolke.example anna")
        return 0

    try:
        with Dienst.starten(
                pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
            namen = dienst.remotes()
            if not namen:
                print("Noch kein Zugang eingerichtet.")
                return 0
            print(f"Eingerichtete Zugänge ({len(namen)}):\n")
            for name in namen:
                # **Die Art, nicht der Name.** Hier stand zuerst der
                # Name des Zugangs; wer seine Nextcloud »meinewolke«
                # nennt, fand damit keinen Anbieter – und bekam weder
                # den richtigen Namen noch den Hinweis aufs Löschen.
                # Was dahintersteckt, weiß nur rclone.
                anbieter = NACH_KENNUNG.get(dienst.art(name))
                if anbieter is None:
                    zusatz = "  – unbekannte Art, kein Aufräumen"
                elif not anbieter.loeschen:
                    zusatz = f"  – {anbieter.name}, dort kann nur gelesen werden"
                else:
                    zusatz = f"  – {anbieter.name}"
                print(f"  {name}{zusatz}")
            print(f"\nAbgelegt in {pfad}")
    except RcloneFehler as fehler:
        print(fehler)
        return 1
    return 0


def neu_anmelden(name: str) -> int:
    """Die Anmeldung eines Zugangs erneuern – auf Deutsch, im Terminal.

    Gebraucht, wenn ein OAuth-Token abgelaufen ist: »empty token found«.
    rclone nennt in dieser Lage selbst einen Befehl, aber der zielt ohne
    ``--config`` auf rclones eigenes Konfigurat und führt dort ins
    Leere. Deshalb dieser hier.
    """
    from .einrichten import erneuern

    pfad = konfiguration()
    if not pfad.exists():
        print("Es gibt noch keine Zugangsdaten.")
        return 1
    pfad.chmod(0o600)

    print(f"Anmeldung für »{name}« erneuern.")
    print("Der Browser öffnet sich dabei; die Eingabetaste nimmt die "
          "Vorgabe in eckigen Klammern.")

    try:
        with Dienst.starten(
                pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
            erneuern(dienst, name, fragen=_antworten)
            # **Nachsehen, nicht behaupten.** Ein Durchlauf ohne
            # Ausnahme heißt nur, dass rclone die Antworten
            # entgegengenommen hat - nicht, dass sie taugen. Mit einem
            # unbrauchbaren Token meldete diese Stelle »Neu
            # angemeldet«, und der Fehler kam erst beim nächsten
            # Durchsehen wieder, wo ihn niemand mehr damit verband.
            try:
                dienst.auflisten(f"{name}:", nur_dateien=False)
            except RcloneFehler as fehler:
                print(f"\nDie Anmeldung wurde gespeichert, aber »{name}« "
                      f"antwortet noch nicht:\n"
                      f"  {fehler.roh}\n\n"
                      f"Dieselbe Anmeldung noch einmal versuchen, oder "
                      f"den Zugang mit »rclone --config {pfad} config "
                      f"delete {name}« wegwerfen und neu anlegen.")
                return 1
            print(f"\nNeu angemeldet: {name} – und nachgesehen, "
                  f"der Zugang antwortet.")
    except Abbruch:
        print("\nAbgebrochen – die bisherige Anmeldung bleibt stehen.")
        return 1
    except RcloneFehler as fehler:
        print(f"\n{fehler}")
        return 1
    return 0


def loeschen(name: str, *, ohne_rueckfrage: bool = False) -> int:
    """Einen Zugang aus den Zugangsdaten entfernen.

    **Das löscht nichts in der Wolke** – nur den Eintrag, mit dem
    WOLKENErnte sich dort anmeldet. Der Satz steht in der Rückfrage,
    weil »löschen« an dieser Stelle nach mehr klingt, als es ist, und
    weil das Gegenteil (jemand glaubt, damit seine Bilder loszuwerden)
    teuer wäre.

    Die Rückfrage verlangt den Namen zum Abtippen. Ein »j« ist zu
    schnell getippt, und im Zweifel steht der falsche Zugang auf dem
    Spiel.
    """
    pfad = konfiguration()
    if not pfad.exists():
        print("Es gibt noch keine Zugangsdaten.")
        return 1
    pfad.chmod(0o600)

    try:
        with Dienst.starten(
                pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
            vorhanden = dienst.remotes()
            if name not in vorhanden:
                print(f"»{name}« steht nicht in den Zugangsdaten.")
                print(f"Vorhanden: {', '.join(vorhanden) or 'keine'}")
                return 1

            if not ohne_rueckfrage:
                print(f"\nDen Zugang »{name}« entfernen?")
                print("In der Wolke wird dabei nichts gelöscht – nur die "
                      "Anmeldedaten hier.")
                print("Bereits geerntete Bilder bleiben im Archiv.")
                try:
                    if input(f"  Zum Bestätigen »{name}« eintippen: "
                             ).strip() != name:
                        print("Abgebrochen.")
                        return 1
                except (EOFError, KeyboardInterrupt):
                    print("\nAbgebrochen.")
                    return 1

            dienst.rufen("config/delete", {"name": name})
            print(f"»{name}« entfernt. "
                  f"Verbleibend: {', '.join(dienst.remotes()) or 'keine'}")
    except RcloneFehler as fehler:
        print(f"\n{fehler}")
        return 1
    return 0


def nextcloud_anlegen(name: str, adresse: str, benutzer: str) -> int:
    """Einen Nextcloud-Zugang einrichten."""
    print(f"Nextcloud-Zugang »{name}« einrichten\n")
    print("**Bitte ein App-Passwort verwenden, nicht das Kontokennwort.**")
    print("Bei eingeschalteter Zwei-Faktor-Anmeldung nimmt Nextcloud das")
    print("Kontokennwort über WebDAV gar nicht an – und ein App-Passwort")
    print("lässt sich einzeln zurückziehen, ohne alles andere zu ändern.\n")

    try:
        kennwort = getpass.getpass("  App-Passwort: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nAbgebrochen.")
        return 1
    if not kennwort:
        print("Ohne Kennwort geht es nicht.")
        return 1

    pfad = konfiguration()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    if not pfad.exists():
        pfad.touch(mode=0o600)
    # Die Datei enthält Zugangsdaten - niemand sonst hat darin zu lesen.
    pfad.chmod(0o600)

    try:
        with Dienst.starten(
                pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
            nextcloud(dienst, name, adresse, benutzer, kennwort)
            print(f"\nAngelegt. Probe – der Inhalt von »{name}:«:\n")
            try:
                eintraege = dienst.auflisten(f"{name}:", nur_dateien=False)
            except RcloneFehler as fehler:
                print(f"  Die Verbindung steht nicht: {fehler}\n")
                print("  Häufigste Ursachen: falsches App-Passwort, oder die")
                print("  Adresse zeigt nicht auf die Nextcloud-Wurzel.")
                return 1
            for eintrag in eintraege[:15]:
                art = "/" if eintrag.get("IsDir") else " "
                print(f"  {art} {eintrag.get('Name')}")
            if len(eintraege) > 15:
                print(f"  … und {len(eintraege) - 15} weitere")
    except NameVergeben as fehler:
        # **Nicht überschreiben, sondern einen freien Namen nennen.**
        # rclone ersetzt einen gleichnamigen Zugang wortlos; wer eine
        # zweite Nextcloud anlegt, verlöre sonst die erste samt
        # App-Passwort.
        print(f"\n{fehler}")
        try:
            with Dienst.starten(
                    pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
                vorschlag = freier_name(dienst, name)
        except RcloneFehler:
            vorschlag = f"{name}-2"
        print(f"\nZum Beispiel so:")
        print(f"  wolkenernte zugang nextcloud {vorschlag} "
              f"{adresse} {benutzer}")
        return 1
    except Abbruch:
        print("\nAbgebrochen.")
        return 1
    except RcloneFehler as fehler:
        print(f"\n{fehler}")
        return 1

    print(f"\nZugangsdaten in {pfad}")
    return 0


def anlegen(art: str, name: str) -> int:
    """Einen Zugang beliebiger Art einrichten, mit Rückfragen."""
    pfad = konfiguration()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    if not pfad.exists():
        pfad.touch(mode=0o600)
    pfad.chmod(0o600)

    print(f"Zugang »{name}« vom Typ »{art}« einrichten.")
    print("Leere Eingabe übernimmt die Vorgabe in eckigen Klammern.")

    try:
        with Dienst.starten(
                pfad, kennwort_holen=kennwort_vom_terminal) as dienst:
            einrichten(dienst, name, art, fragen=_antworten)
            print(f"\nAngelegt: {dienst.remotes()}")
    except Abbruch:
        print("\nAbgebrochen.")
        return 1
    except RcloneFehler as fehler:
        print(f"\n{fehler}")
        return 1
    return 0
