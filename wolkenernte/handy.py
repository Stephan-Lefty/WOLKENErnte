"""Ein angeschlossenes Handy als Quelle.

**Ein eingehängtes Handy ist für Linux ein gewöhnlicher Ordner.** Unter
``/run/user/<uid>/gvfs/mtp:host=…/`` liegen die Bilder, und von dort
kann WOLKENErnte sie ernten wie aus jedem anderen Ordner. Neu ist hier
nur, was davor kommt: das Gerät finden, einhängen, und entscheiden, was
überhaupt geholt werden muss.

**Was die Messung am 03.12.2026 ergeben hat** (Motorola edge 50 neo,
550 Aufnahmen, 2,71 GB):

*Die Verbindung braucht vier Schritte, drei davon am Telefon.*
Einstecken allein genügt nicht – der Rechner sieht dann ein Gerät, aber
keinen Speicher; die USB-Betriebsart stand auf ``adb``. Erst nach dem
Umstellen auf Dateiübertragung, dem Entsperren und der Rückfrage am
Gerät erscheint ein MTP-Datenträger. **Und gvfs hängt ihn nicht von
allein ein** – das muss dieses Modul tun. Ein Auslöser, der beim
Einstecken feuert, käme also drei Schritte zu früh.

*Geschwindigkeit ist kein Problem.* 15 MB/s über MTP, und 556
Dateinamen samt Größen in 0,2 Sekunden.

*Der Abgleich braucht gar keine Übertragung.* Name und Größe gegen die
Datenbank beantworten für 533 von 550 Aufnahmen die Frage »schon da?«,
ohne ein Byte vom Telefon zu holen.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .lokal import MEDIEN

#: Namensanfänge, die **nie** geholt werden.
#:
#: ``.trashed-`` ist Androids Papierkorb: gelöschte Bilder, die auf ihre
#: endgültige Entfernung warten. Sie zu ernten hieße, eine Entscheidung
#: des Anwenders rückgängig zu machen – und zwar unbemerkt. Am
#: Testgerät lagen sechs davon mitten zwischen den echten Aufnahmen.
#:
#: ``.pending-`` ist eine Datei, die gerade geschrieben wird. Sie jetzt
#: zu lesen ergäbe ein halbes Bild.
GESPERRT = (".trashed-", ".pending-")

#: Ordner, in denen Handys ihre Aufnahmen ablegen.
BILDORDNER = ("DCIM", "Pictures", "Movies")


@dataclass(frozen=True)
class Geraet:
    """Ein MTP-Gerät, eingehängt oder nicht."""

    name: str
    aktivierung: str
    """Die ``mtp://…``-Adresse, mit der sich gvfs einhängen lässt."""

    pfad: Path | None = None
    """Wo es eingehängt ist – ``None``, solange es das nicht ist."""

    @property
    def eingehaengt(self) -> bool:
        return self.pfad is not None and self.pfad.is_dir()


class HandyFehler(Exception):
    """Das Gerät ließ sich nicht ansprechen."""


def _gvfs_wurzel() -> Path:
    return Path(f"/run/user/{os.getuid()}/gvfs")


def _eingehaengte() -> dict[str, Path]:
    """Was gerade unter gvfs liegt, nach Gerätekennung."""
    wurzel = _gvfs_wurzel()
    if not wurzel.is_dir():
        return {}
    gefunden = {}
    try:
        for eintrag in wurzel.iterdir():
            if eintrag.name.startswith("mtp:host="):
                gefunden[eintrag.name[len("mtp:host="):]] = eintrag
    except OSError:
        return {}
    return gefunden


def geraete() -> list[Geraet]:
    """Alle MTP-Geräte, die gvfs kennt – eingehängt oder nicht.

    Gefragt wird ``gio``, weil es dieselbe Sicht hat wie der
    Dateimanager. Ohne ``gio`` gibt es eine leere Liste und keinen
    Fehler: Wer kein gvfs hat, soll das Programm trotzdem benutzen
    können.
    """
    try:
        lauf = subprocess.run(["gio", "mount", "-li"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []

    offen = _eingehaengte()
    gefunden: list[Geraet] = []
    for treffer in re.finditer(r"activation_root=(mtp://([^/\s]+)/)",
                               lauf.stdout):
        adresse, kennung = treffer.group(1), treffer.group(2)
        gefunden.append(Geraet(name=_lesbar(kennung), aktivierung=adresse,
                               pfad=offen.get(kennung)))
    return gefunden


def _lesbar(kennung: str) -> str:
    """Aus ``motorola_motorola_edge_50_neo_AB12CD34EF`` etwas Lesbares.

    **Die Seriennummer fällt weg.** Sie steht am Ende der Kennung, sagt
    dem Anwender nichts und hat in einem Protokoll oder einem
    Bildschirmfoto nichts verloren.
    """
    teile = kennung.split("_")
    if len(teile) > 1 and re.fullmatch(r"[A-Z0-9]{8,}", teile[-1]):
        teile = teile[:-1]
    # Hersteller doppelt am Anfang - »motorola_motorola_edge« -> »motorola edge«
    if len(teile) > 1 and teile[0].lower() == teile[1].lower():
        teile = teile[1:]
    return " ".join(teile) or kennung


def einhaengen(geraet: Geraet, *, frist: float = 60.0) -> Geraet:
    """Das Gerät einhängen und den Pfad zurückgeben.

    **Das muss sein, gvfs tut es nicht von allein.** Am 03.12.2026
    nachgesehen: Der Datenträger ist sichtbar, ``/run/user/…/gvfs/``
    bleibt aber leer, bis jemand ``gio mount`` aufruft.
    """
    if geraet.eingehaengt:
        return geraet
    try:
        lauf = subprocess.run(["gio", "mount", geraet.aktivierung],
                              capture_output=True, text=True, timeout=frist)
    except FileNotFoundError:
        raise HandyFehler(
            "»gio« fehlt – ohne gvfs lässt sich kein Handy einhängen. "
            "Unter Arch und Manjaro: gvfs und gvfs-mtp.")
    except subprocess.SubprocessError as fehler:
        raise HandyFehler(f"Einhängen misslang: {fehler}")

    kennung = geraet.aktivierung[len("mtp://"):].rstrip("/")
    pfad = _eingehaengte().get(kennung)
    if pfad is None:
        meldung = (lauf.stderr or lauf.stdout).strip().splitlines()
        grund = meldung[-1] if meldung else "ohne Angabe eines Grundes"
        raise HandyFehler(
            f"{geraet.name} ließ sich nicht einhängen: {grund}\n\n"
            f"Das liegt fast immer am Telefon, nicht am Rechner:\n"
            f"  • Die USB-Betriebsart muss auf Dateiübertragung stehen – "
            f"»Nur laden« und »ADB« reichen nicht.\n"
            f"  • Der Bildschirm muss entsperrt sein.\n"
            f"  • Eine Rückfrage am Gerät nach dem Zugriff auf die "
            f"Gerätedaten muss beantwortet sein.")
    return Geraet(geraet.name, geraet.aktivierung, pfad)


def ist_gesperrt(name: str) -> bool:
    """Ob diese **Datei** grundsätzlich nicht geholt wird."""
    return name.startswith(GESPERRT) or name.startswith(".")


def liegt_im_versteckten(datei: Path, wurzel: Path) -> bool:
    """Ob auf dem Weg dorthin ein versteckter Ordner liegt.

    **Der Dateiname allein genügt nicht.** Android legt seinen
    Zwischenspeicher in ``Pictures/.thumbnails`` ab, und die Dateien
    *darin* heißen ganz normal. Am 03.12.2026 am Testgerät gezählt:
    904 von 1.269 vermeintlich neuen Aufnahmen waren Vorschaubilder
    aus genau diesen Ordnern.

    **Dieselbe Verwechslung gab es im Projekt schon einmal.** Im
    September hätte ein ``rglob("*")`` über das eigene Archiv 1.470
    Vorschaubilder aus ``.wolkenernte/vorschau/`` als Bestand
    eingetragen. Die Lehre damals wie heute: Ein Zwischenspeicher sieht
    für eine rekursive Suche aus wie ein Bilderordner.
    """
    try:
        rest = datei.relative_to(wurzel)
    except ValueError:
        return False
    return any(teil.startswith(".") for teil in rest.parts[:-1])


def bilder(geraet: Geraet) -> list[Path]:
    """Alle Aufnahmen auf dem Gerät – ohne Papierkorb.

    Gesucht wird in ``DCIM``, ``Pictures`` und ``Movies``, und zwar in
    jedem Speicher, den das Gerät anbietet (»Interner gemeinsamer
    Speicher«, Speicherkarten). Die Namen der Speicher sind
    sprachabhängig, deshalb wird nicht nach ihnen gesucht, sondern
    einfach jede oberste Ebene durchgesehen.
    """
    if not geraet.eingehaengt:
        raise HandyFehler(f"{geraet.name} ist nicht eingehängt.")

    # **Eingehängt heißt nicht lesbar.** Ein gesperrtes Telefon gibt
    # über MTP gar nichts heraus – nicht einmal die Liste seiner
    # Speicher. Der Einhängepunkt steht trotzdem da, und ohne diese
    # Unterscheidung meldete das Programm »0 Aufnahmen«: Das liest sich
    # wie »dein Handy hat keine Fotos« und schickt in die Irre.
    # Am 03.12.2026 genau so erlebt, nachdem der Bildschirm wieder
    # zugegangen war.
    try:
        speicher_liste = sorted(geraet.pfad.iterdir())
    except OSError as fehler:
        raise HandyFehler(f"{geraet.name} antwortet nicht: {fehler}")

    if not speicher_liste:
        raise HandyFehler(
            f"{geraet.name} ist eingehängt, gibt aber nichts heraus – "
            f"nicht einmal die Liste seiner Speicher.\n\n"
            f"Das heißt fast immer: Der Bildschirm ist gesperrt. Android "
            f"gibt den Speicher nur bei entsperrtem Gerät frei, auch wenn "
            f"die Dateiübertragung schon eingeschaltet ist. Entsperren "
            f"und den Befehl wiederholen.")

    gefunden: list[Path] = []
    for speicher in speicher_liste:
        if not speicher.is_dir():
            continue
        for ordner in BILDORDNER:
            wurzel = speicher / ordner
            if not wurzel.is_dir():
                continue
            for datei in sorted(wurzel.rglob("*")):
                if not datei.is_file():
                    continue
                if ist_gesperrt(datei.name):
                    continue
                if liegt_im_versteckten(datei, wurzel):
                    continue
                if datei.suffix.lower() in MEDIEN:
                    gefunden.append(datei)
    return gefunden


# -- Was muss überhaupt geholt werden? ------------------------------------

@dataclass
class Abgleich:
    """Was ein Handy gegenüber dem Archiv zu bieten hat."""

    neu: list[Path]
    """Kennt das Archiv gar nicht."""

    schon_da: list[Path]
    """Gleicher Name und gleiche Größe – nichts zu tun."""

    abweichend: list[tuple[Path, str, object]]
    """Handy-Datei, Pfad im Archiv, Urteil."""

    gesperrt: int = 0
    """Übersprungen, weil Papierkorb oder halb geschrieben."""

    def __str__(self) -> str:
        from .fassungen import Urteil

        besser = sum(1 for _, _, u in self.abweichend if u is Urteil.LINKS)
        zeilen = [f"{len(self.neu)} neu",
                  f"{len(self.schon_da)} schon im Archiv"]
        if besser:
            zeilen.append(f"{besser} auf dem Handy in besserer Qualität")
        andere = len(self.abweichend) - besser
        if andere:
            zeilen.append(f"{andere} weichen sonst ab")
        if self.gesperrt:
            zeilen.append(f"{self.gesperrt} übersprungen (Papierkorb)")
        return ", ".join(zeilen)


def _archivstand(archiv: Path) -> tuple[dict, set]:
    """Namen und Größen aus der Datenbank – ohne das Archiv zu lesen."""
    import sqlite3

    from .bestand import ORT

    ort = archiv / ORT
    if not ort.exists():
        return {}, set()
    db = sqlite3.connect(f"file:{ort}?mode=ro", uri=True, timeout=10)
    try:
        nach_name: dict[str, list[tuple[int, str]]] = {}
        groessen: set[int] = set()
        for groesse, pfad in db.execute(
                "SELECT groesse, pfad FROM bild WHERE pfad IS NOT NULL"):
            nach_name.setdefault(Path(pfad).name.lower(), []).append(
                (groesse, pfad))
            groessen.add(groesse)
    finally:
        db.close()
    return nach_name, groessen


def abgleichen(archiv: Path, dateien: list[Path], *, melden=None) -> Abgleich:
    """Vergleichen, **ohne etwas zu übertragen** – solange es geht.

    Name und Größe stehen im Verzeichnis des Geräts und sind in
    Sekundenbruchteilen da; am Testgerät beantworteten sie für 533 von
    550 Aufnahmen die Frage »schon da?«. Gelesen wird nur, wo sie
    abweichen – das waren 14 Dateien statt 550.
    """
    from .fassungen import Urteil, fassung_von, vergleichen

    nach_name, groessen = _archivstand(archiv)
    ergebnis = Abgleich(neu=[], schon_da=[], abweichend=[])

    for nummer, datei in enumerate(dateien, 1):
        if melden and (nummer % 25 == 0 or nummer == len(dateien)):
            melden(nummer, len(dateien))
        try:
            groesse = datei.stat().st_size
        except OSError:
            continue

        treffer = nach_name.get(datei.name.lower())
        if treffer is None:
            # **Auch ohne Namensgleichheit kann es dieselbe Datei
            # sein** – umbenannt beim Übernehmen ins Archiv. Die Größe
            # allein beweist nichts, taugt aber als Vorfilter; der
            # Beweis fällt beim Ernten über die Prüfsumme.
            (ergebnis.schon_da if groesse in groessen
             else ergebnis.neu).append(datei)
            continue

        if any(a_groesse == groesse for a_groesse, _ in treffer):
            ergebnis.schon_da.append(datei)
            continue

        # **Der Dateiname ist kein Beweis.** Im Bestand des Entwicklers
        # sind 157 Namen doppelt vergeben – »DSC02541.JPG« gibt es
        # zweimal, und WhatsApp vergibt »IMG-20230522-WA0000.jpg« ohne
        # jede Rücksicht auf Eindeutigkeit. Den ersten Treffer zu
        # nehmen hieße, womöglich gegen ein **anderes Bild** zu
        # vergleichen; in Stufe 2 würde damit die falsche Datei
        # weggeräumt.
        #
        # Deshalb entscheidet der Wahrnehmungs-Fingerabdruck, welcher
        # Kandidat gemeint ist – dieselbe Mechanik, mit der das
        # Programm seit jeher Doppelgänger findet. Findet sich keiner,
        # gilt die Datei als neu: zwei Bilder im Archiv sind besser als
        # eine falsche Entscheidung.
        partner = _derselbe(datei, archiv, treffer)
        if partner is None:
            ergebnis.neu.append(datei)
            continue

        links = fassung_von(datei)
        rechts = fassung_von(archiv / partner)
        ergebnis.abweichend.append((datei, partner, vergleichen(links, rechts)))

    return ergebnis


def _derselbe(datei: Path, archiv: Path,
              kandidaten: list[tuple[int, str]]) -> str | None:
    """Welcher Archivpfad dieselbe Aufnahme zeigt – oder keiner.

    Verglichen wird über :func:`aehnlich.fingerabdruck`, und zwar mit
    derselben Schwelle wie bei der Doppelgängersuche. Ein Fingerabdruck
    ohne Aussagekraft – ein fast einfarbiges Bild – zählt **nicht** als
    Treffer: Zwei weiße Flächen sehen sich zwangsläufig ähnlich.
    """
    from .aehnlich import SCHWELLE, abstand, aussagekraeftig, fingerabdruck

    meiner = fingerabdruck(datei)
    if meiner is None or not aussagekraeftig(meiner):
        return None

    bester, bester_abstand = None, SCHWELLE + 1
    for _, pfad in kandidaten:
        seiner = fingerabdruck(archiv / pfad)
        if seiner is None or not aussagekraeftig(seiner):
            continue
        d = abstand(meiner, seiner)
        if d < bester_abstand:
            bester, bester_abstand = pfad, d
    return bester if bester_abstand <= SCHWELLE else None


def bericht(archiv: Path, *, holen: bool = False) -> int:
    """Der Befehl ``wolkenernte handy``."""
    from .fassungen import Urteil

    gefunden = geraete()
    if not gefunden:
        print("Kein Handy gefunden.\n")
        print("Zum Anschließen gehören vier Schritte, drei davon am Gerät:")
        print("  1. anstecken")
        print("  2. am Handy die USB-Betriebsart auf Dateiübertragung "
              "stellen")
        print("  3. entsperren und die Rückfrage nach dem Zugriff "
              "beantworten")
        print("  4. dann diesen Befehl noch einmal")
        return 1

    for roh in gefunden:
        print(f"=== {roh.name} ===")
        # **Beide Schritte im selben Fangnetz.** Ein erster Entwurf
        # fing nur das Einhängen ab; die Meldung über das gesperrte
        # Telefon flog dann als unbehandelte Ausnahme mitsamt
        # Rückverfolgung heraus - eine verständliche Auskunft, die wie
        # ein Programmabsturz aussieht.
        try:
            geraet = einhaengen(roh)
            dateien = bilder(geraet)
        except HandyFehler as fehler:
            print(f"{fehler}\n")
            continue
        print(f"  {len(dateien)} Aufnahmen (Papierkorb ausgenommen)")
        if not dateien:
            continue

        def melden(nummer: int, gesamt: int) -> None:
            print(f"  {nummer}/{gesamt} verglichen", end="\r", flush=True)

        ergebnis = abgleichen(archiv, dateien, melden=melden)
        print(" " * 40, end="\r")
        print(f"  {ergebnis}")

        if ergebnis.abweichend:
            print("\n  Abweichungen:")
            for datei, a_pfad, urteil in ergebnis.abweichend:
                marke = {Urteil.LINKS: "Handy besser ",
                         Urteil.RECHTS: "Archiv besser",
                         Urteil.VERSCHIEDEN: "beide behalten",
                         Urteil.GLEICH: "gleich       ",
                         Urteil.UNKLAR: "unklar       "}[urteil]
                print(f"    {marke}  {datei.name}")

        if not holen:
            print(f"\n  Probelauf – nichts geholt. Mit --holen übernehmen.")
            continue

        zu_holen = list(ergebnis.neu)
        # **Die besseren Fassungen kommen mit, ersetzen aber nichts.**
        # Sie landen als zweite Datei im Archiv; das Wegräumen der
        # schlechteren ist ein eigener, ausdrücklicher Schritt. Hier
        # etwas zu überschreiben hieße, im Archiv zu löschen - und das
        # verspricht das Programm an jeder anderen Stelle nicht zu tun.
        zu_holen += [d for d, _, u in ergebnis.abweichend
                     if u in (Urteil.LINKS, Urteil.VERSCHIEDEN)]
        if not zu_holen:
            print("\n  Nichts zu holen – das Archiv ist vollständig.")
            continue

        # **Eine Quelle, keine Dateiliste.** `ernten` erwartet Ordner,
        # ZIPs oder Wolkenzugänge; 388 einzelne Pfade endeten in »ist
        # kein Ordner«, und zwar wortlos mitten im Lauf. Der Ordner
        # wird auf die Auswahl beschränkt - so bleibt Androids
        # Zwischenspeicher draußen, auch wenn er im selben Baum liegt.
        from .ernten import ernten_mit_bilanz
        from .lokal import Ordner

        print(f"\n  {len(zu_holen)} Dateien werden geholt …")
        quelle = Ordner(geraet.pfad, nur=set(zu_holen))
        quelle.art = geraet.name
        bilanz = ernten_mit_bilanz(archiv, [quelle])
        print(f"  {bilanz}")

        # **Holen allein genügt nicht.** Ohne `erfassen` stehen die
        # Bilder auf der Platte, aber in keiner Datenbankzeile – in
        # der Oberfläche gibt es sie dann nicht. Am 03.12.2026 genau
        # so erlebt: 387 Dateien geholt, Datenbank unverändert bei
        # 15.191. Beim Takeout war derselbe Schritt schon einmal
        # vergessen worden.
        #
        # Die Schlagwörter aus Datum, Name und Maßen kommen mit; sie
        # kosten für ein paar hundert Bilder Sekunden und brauchen
        # kein Fremdpaket. Die Bilderkennung bleibt ein eigener,
        # ausdrücklicher Schritt.
        from .erfassung import erfassen
        from .verschlagworten import verschlagworten

        print("\n  Orte, Titel und Alben erfassen …")
        erfassen(archiv, [quelle])
        print("  Schlagwörter aus Datum und Namen …")
        verschlagworten(archiv, mit_bilderkennung=False)

        print(f"\n  Auf dem Handy wurde nichts gelöscht.")
    return 0
