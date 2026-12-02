"""Einen Zugang zu einem Wolkenspeicher einrichten.

rclone führt dabei ein Gespräch: Es stellt eine Frage, bekommt eine
Antwort, stellt die nächste. Über die Schnittstelle sieht das so aus,
dass jeder Aufruf von ``config/create`` entweder eine Frage zurückgibt
oder meldet, dass es fertig ist.

**Der Ablauf ist für alle Anbieter derselbe.** Anbieterspezifisch sind
nur die Startangaben und die Beschriftungen – die Fragen selbst kommen
von rclone und werden hier nur weitergereicht. Das ist der Grund, warum
dieselben knapp hundert Zeilen Nextcloud, Dropbox, OneDrive, pCloud,
Proton Drive und iCloud tragen: Wer OneDrive einrichtet, bekommt eine
Laufwerksliste, die rclone erst zur Laufzeit von Microsoft holt – die
kann kein Programm vorher kennen.

**Drei Zustände, nicht zwei.** Die Antwort kann auch ein reiner Fehler
ohne Frage sein; iCloud macht das, wenn der 2FA-Code leer bleibt.
rclones eigenes Beispielprogramm behandelt diesen Fall nicht und liefe
dort in einen Absturz.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .rclone import Dienst, RcloneFehler


# Was rclone fragt, auf Deutsch.
#
# **Nur, was wirklich vorkommt.** Jeder Eintrag hier ist an einem
# laufenden rclone beobachtet worden, nicht aus der Doku abgeschrieben:
# Die Schlüssel sind die Namen, die `config/create` und `config/update`
# im Feld `Option.Name` zurückgeben. Was nicht in der Liste steht,
# bleibt englisch stehen - ein halb übersetzter Dialog ist schlimmer als
# ein englischer, weil dann niemand mehr weiß, wessen Worte er liest.
#
# Zahlen und Adressen bleiben drin: Sie sind das, was jemand in eine
# Suchmaschine tippt, wenn er nicht weiterkommt.
UEBERSETZT: dict[str, str] = {
    "config_shared_client_id":
        "Google stellt die gemeinsame Kennung, mit der rclone sich bei "
        "Google Drive anmeldet, im Laufe des Jahres 2026 ab. Danach "
        "braucht es eine eigene:\n"
        "https://rclone.org/drive/#making-your-own-client-id\n\n"
        "Vorerst die gemeinsame Kennung weiterbenutzen?",
    "config_is_local":
        "Soll der Browser auf diesem Rechner geöffnet werden, um die "
        "Anmeldung durchzuführen?\n"
        "  Ja  – dieser Rechner hat einen Browser (der Normalfall)\n"
        "  Nein – rclone läuft auf einem Rechner ohne Bildschirm; die "
        "Anmeldung geschieht dann auf einem zweiten Gerät",
    "config_token":
        "Fügen Sie hier die Zeichenkette ein, die »rclone authorize« auf "
        "dem Gerät mit Browser ausgegeben hat.\n"
        "Anleitung: https://rclone.org/remote_setup/",
    "config_change_team_drive":
        "Soll dieser Zugang auf ein gemeinsames Laufwerk (Shared Drive, "
        "früher Team Drive) zeigen statt auf »Meine Ablage«?",
    "config_change_config":
        "Die Einstellungen ändern?",
    "config_refresh_token":
        "Es liegt bereits ein Token vor. Jetzt ein neues holen?",
}


def eingedeutscht(name: str, englisch: str) -> str:
    """Den deutschen Text zu einer rclone-Frage, sonst den englischen.

    Getrennt von :class:`Frage`, damit es sich einzeln prüfen lässt –
    und damit sichtbar bleibt, dass hier **ersetzt** und nicht
    automatisch übersetzt wird.
    """
    return UEBERSETZT.get(name) or englisch


@dataclass(frozen=True)
class Frage:
    """Was rclone vom Anwender wissen will."""

    name: str
    hilfe: str = ""
    vorgabe: str = ""
    art: str = "string"
    """``string``, ``bool``, ``int`` – bestimmt, wie gefragt wird."""

    pflicht: bool = False
    geheim: bool = False
    """Ein Kennwort. Nicht anzeigen, nicht protokollieren."""

    auswahl: list[str] = field(default_factory=list)
    nur_auswahl: bool = False
    """Ob **nur** die Vorschläge zulässig sind."""

    fehler: str = ""
    """Was beim letzten Versuch schiefging."""

    @classmethod
    def aus_antwort(cls, option: dict, fehler: str = "") -> Frage:
        beispiele = option.get("Examples") or []
        return cls(
            name=option.get("Name", ""),
            hilfe=eingedeutscht(option.get("Name", ""),
                                (option.get("Help") or "").strip()),
            vorgabe=str(option.get("Default") or ""),
            art=option.get("Type", "string"),
            pflicht=bool(option.get("Required")),
            geheim=bool(option.get("IsPassword")),
            auswahl=[str(b.get("Value", "")) for b in beispiele],
            nur_auswahl=bool(option.get("Exclusive")),
            fehler=fehler,
        )


class Abbruch(Exception):
    """Der Anwender hat die Einrichtung abgebrochen."""


class NameVergeben(Exception):
    """Unter diesem Namen gibt es schon einen Zugang."""


def vergeben(dienst: Dienst, name: str) -> bool:
    """Ob dieser Name schon belegt ist."""
    try:
        return name in dienst.remotes()
    except Exception:       # noqa: BLE001
        # Lässt sich die Liste nicht holen, ist »belegt« die
        # gefährlichere Antwort: Sie verhindert das Anlegen. »Frei« zu
        # behaupten hieße, im Zweifel zu überschreiben.
        return False


def freier_name(dienst: Dienst, wunsch: str = "meinewolke") -> str:
    """Ein Name, unter dem noch nichts liegt: ``meinewolke``,
    ``meinewolke-2``, ``meinewolke-3`` …

    **Warum das nötig ist.** Der Anmeldedialog schlug bisher *immer*
    »meinewolke« vor. Wer eine zweite Nextcloud anlegte und den
    Vorschlag stehen ließ, überschrieb damit die erste – rclone ersetzt
    einen gleichnamigen Zugang wortlos. Gemessen am echten Verhalten:
    Nach dem zweiten Anlegen stand nur noch ein Zugang in der Liste,
    mit den Daten des zweiten. Der erste war weg, samt App-Passwort.
    """
    try:
        belegt = set(dienst.remotes())
    except Exception:       # noqa: BLE001
        return wunsch
    if wunsch not in belegt:
        return wunsch
    for nummer in range(2, 100):
        kandidat = f"{wunsch}-{nummer}"
        if kandidat not in belegt:
            return kandidat
    return wunsch


def einrichten(
    dienst: Dienst,
    name: str,
    art: str,
    *,
    angaben: dict[str, str] | None = None,
    fragen: Callable[[Frage], str | None] | None = None,
    hoechstens: int = 60,
    endpunkt: str = "config/create",
) -> None:
    """Einen Zugang anlegen und dabei alle Rückfragen beantworten.

    ``angaben`` sind die Werte, die von vornherein feststehen – etwa
    Adresse und Benutzername bei Nextcloud. ``fragen`` wird für alles
    aufgerufen, was rclone darüber hinaus wissen will; gibt es ``None``
    zurück, bricht die Einrichtung ab.

    Ohne ``fragen`` läuft nur durch, was ohne Rückfragen auskommt –
    Nextcloud etwa, wenn alle Angaben mitgegeben wurden.
    """
    angaben = dict(angaben or {})

    # rclone soll den Browser nicht selbst öffnen: Bei einer
    # Fensteranwendung soll das Programm entscheiden, wann und wie.
    angaben.setdefault("config_auth_no_browser", "true")

    opt: dict = {"nonInteractive": True, "obscure": True}

    for _ in range(hoechstens):
        antwort = dienst.rufen(endpunkt, {
            # **Die Angaben müssen bei jedem Durchgang vollständig
            # mitgeschickt werden**, nicht nur beim ersten. So steht es
            # in rclones Dokumentation zu --continue, und es ist die
            # Sorte Fehler, die sich erst beim dritten Anbieter zeigt.
            "name": name, "type": art, "parameters": angaben, "opt": opt,
        })

        zustand = antwort.get("State") or ""
        if not zustand:
            return  # fertig

        option = antwort.get("Option")
        fehler = antwort.get("Error") or ""

        if option is None:
            # Reiner Fehlerzustand ohne Frage - iCloud macht das bei
            # leerem 2FA-Code. Mit demselben Zustand und leerer Antwort
            # weiter, sonst dreht sich das Gespräch im Kreis.
            if not fehler:
                raise RcloneFehler(
                    f"rclone meldet Zustand {zustand!r} ohne Frage und ohne Grund."
                )
            antwortwert = ""
        else:
            if fragen is None:
                raise RcloneFehler(
                    f"rclone fragt nach {option.get('Name')!r}, "
                    "aber es ist niemand da, der antworten könnte."
                )
            gegeben = fragen(Frage.aus_antwort(option, fehler))
            if gegeben is None:
                raise Abbruch("Einrichtung abgebrochen.")
            antwortwert = gegeben

        opt = {**opt, "continue": True, "state": zustand, "result": antwortwert}

    raise RcloneFehler(
        f"Die Einrichtung von {name} kam nach {hoechstens} Schritten "
        "zu keinem Ende."
    )


def erneuern(dienst: Dienst, name: str, *,
             fragen: Callable[[Frage], str | None] | None = None) -> None:
    """Die Anmeldung eines bestehenden Zugangs erneuern.

    **Dasselbe Gespräch wie beim Anlegen, nur über ``config/update``.**
    rclones eigener Befehl dafür heißt ``config reconnect``; über die
    Schnittstelle gibt es ihn nicht, wohl aber dieselbe Zustandsmaschine
    – an einem Google-Drive-Zugang ohne Token nachgesehen, sie beginnt
    bei ``client_id_warning`` und führt über ``*oauth-authorize`` zum
    Token.

    Die Art wird aus dem Konfigurat gelesen, nicht erfragt: Ein
    Erneuern, bei dem man die Art falsch angeben kann, würde einen
    funktionierenden Zugang überschreiben.
    """
    art = dienst.art(name)
    if not art:
        raise RcloneFehler(
            f"»{name}« steht nicht in den Zugangsdaten. "
            f"Vorhanden: {', '.join(dienst.remotes()) or 'keine'}")
    einrichten(dienst, name, art, fragen=fragen, endpunkt="config/update")


def nextcloud_adresse(eingabe: str, benutzer: str) -> str:
    """Aus einer Nextcloud-Adresse die machen, die rclone braucht.

    **Sie muss auf ``/remote.php/dav/files/BENUTZER/`` enden.** Endet
    sie auf das ältere ``/remote.php/webdav/``, greift rclones
    Erkennung für stückweises Hochladen nicht, und Übertragungen
    scheitern erst später und ohne erkennbaren Zusammenhang. rclones
    eigene Dokumentation zeigt im Beispiel bis heute die alte Form.

    Deshalb wird hier zurechtgerückt, statt sich auf die Eingabe zu
    verlassen.
    """
    adresse = eingabe.strip().rstrip("/")
    for anhang in ("/remote.php/webdav", "/remote.php/dav/files",
                   "/remote.php/dav", "/remote.php"):
        if adresse.endswith(anhang):
            adresse = adresse[: -len(anhang)]
            break
    # Ein bereits vollständiger Pfad mit Benutzernamen am Ende.
    if "/remote.php/dav/files/" in eingabe:
        adresse = eingabe.split("/remote.php/dav/files/")[0]
    return f"{adresse}/remote.php/dav/files/{benutzer}/"


def nextcloud(
    dienst: Dienst, name: str, adresse: str, benutzer: str, kennwort: str,
    *, ersetzen: bool = False,
) -> None:
    """Einen Nextcloud-Zugang anlegen.

    Der einfachste Fall überhaupt: WebDAV kennt keine Rückfragen, alles
    steht von vornherein fest.

    **Ein App-Passwort verwenden, nicht das Kontokennwort.** Bei
    eingeschalteter Zwei-Faktor-Anmeldung nimmt Nextcloud das
    Kontokennwort über WebDAV gar nicht an – und ein Kennwort, das nur
    für dieses eine Programm gilt, lässt sich einzeln zurückziehen.

    **Ein belegter Name wird nicht stillschweigend überschrieben.**
    rclone tut genau das: ``config/create`` ersetzt einen gleichnamigen
    Zugang wortlos. Wer eine zweite Nextcloud anlegte und den
    vorgeschlagenen Namen stehen ließ, verlor damit die erste – Adresse,
    Benutzer und App-Passwort. Ohne ``ersetzen=True`` kommt hier
    stattdessen :class:`NameVergeben` heraus.
    """
    if not ersetzen and vergeben(dienst, name):
        raise NameVergeben(
            f"Einen Zugang namens »{name}« gibt es schon. Wählen Sie einen "
            f"anderen Namen – sonst geht der bisherige verloren."
        )
    einrichten(dienst, name, "webdav", angaben={
        "url": nextcloud_adresse(adresse, benutzer),
        "vendor": "nextcloud",
        "user": benutzer,
        "pass": kennwort,
    })
