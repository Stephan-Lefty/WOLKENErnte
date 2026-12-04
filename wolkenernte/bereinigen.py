"""Schlechtere Fassungen derselben Aufnahme wegräumen.

**Das ist der einzige Ort, an dem WOLKENErnte etwas im Archiv
anfasst.** Überall sonst gilt: kopieren, nie verschieben, nichts
löschen ohne Nachweis. Hier wird eine Datei aus dem Bestand genommen –
und deshalb gelten hier die strengsten Regeln des ganzen Programms.

**Gelöscht wird nichts, es wird abgelegt.** Die schlechtere Fassung
wandert nach ``.wolkenernte/abgelegt/`` und behält dort ihren Pfad.
Ein Protokoll hält jeden Zug fest, ``--zurueck`` macht alles
rückgängig. Wer Platz braucht, leert den Ordner selbst – dann ist es
seine Entscheidung und nicht unsere.

**Entschieden wird nur, wo es eindeutig ist.** Die Regel steht in
:mod:`fassungen` und wurde am 03.12.2026 an echten Daten gemessen:
Anderes Seitenverhältnis heißt anderes Bild (ein Zuschnitt, den jemand
absichtlich gemacht hat), und ohne Maße – bei Videos – wird gar nicht
geurteilt. Beides bleibt hier liegen.

**Und gepaart wird über den Fingerabdruck, nicht über den Namen.** Im
Bestand des Entwicklers sind 157 Dateinamen doppelt vergeben; wer dem
Namen traut, räumt das falsche Bild weg.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .bestand import ORT, Bestand
from .fassungen import (
    Urteil,
    fassung_von,
    in_worten,
    ist_bearbeitet,
    vergleichen,
)

#: Wohin die schlechteren Fassungen wandern.
ABGELEGT = ".wolkenernte/abgelegt"

#: Wo steht, was weggeräumt wurde.
PROTOKOLL = ".wolkenernte/bereinigt.jsonl"

#: Fassungen, die der Anwender ausdrücklich behalten will.
#:
#: **Ein Widerspruch muss dauerhaft sein.** Wer tausend Entscheidungen
#: durchsieht und bei dreißig widerspricht, soll das nicht beim
#: nächsten Lauf wiederholen müssen. Eine Durchsicht, deren Ergebnis
#: verfällt, ist vergebliche Mühe.
AUSGENOMMEN = ".wolkenernte/nicht-wegraeumen.txt"


def ausnahmen_lesen(archiv: Path) -> set[str]:
    """Welche Fassungen von Hand ausgenommen wurden."""
    datei = archiv / AUSGENOMMEN
    if not datei.is_file():
        return set()
    return {z.strip() for z in datei.read_text("utf-8").splitlines()
            if z.strip() and not z.startswith("#")}


def ausnahmen_schreiben(archiv: Path, pfade: set[str]) -> None:
    """Die Ausnahmen festhalten – als lesbare Liste, nicht als Datenbank.

    Eine Textdatei lässt sich mit jedem Editor ansehen und
    richtigstellen. Das gehört zu einer Entscheidung, die der Anwender
    gefällt hat und nicht das Programm.
    """
    datei = archiv / AUSGENOMMEN
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(
        "# Diese Fassungen bleiben im Archiv – von Hand ausgenommen.\n"
        "# Eine Zeile je Pfad; wer eine Zeile löscht, hebt die Ausnahme auf.\n"
        + "\n".join(sorted(pfade)) + "\n", "utf-8")


@dataclass(frozen=True)
class Vorschlag:
    """Eine Fassung, die weg könnte – und die, die bleibt."""

    behalten: str
    ablegen: str
    grund: str

    abstand: float = 0.0
    """Wie deutlich die bessere gewinnt. Klein heißt: knappe Sache."""

    def __str__(self) -> str:
        return f"{self.ablegen}\n      → zugunsten von {self.behalten}\n      {self.grund}"


def planen(archiv: Path, *, melden=None) -> tuple[list[Vorschlag], int]:
    """Was sich wegräumen ließe – ohne irgendetwas anzufassen.

    Gibt die Vorschläge zurück und daneben, wie viele Gruppen
    insgesamt angesehen wurden. Die Differenz sind die Gruppen, in
    denen **nicht** entschieden wurde: verschiedene Ausschnitte,
    Videos, bytegleiche Dateien.
    """
    from .doppelgaenger import finden

    # **Nur die sicheren Gruppen.** `finden` stuft selbst ein; bloß
    # ähnliche Bilder – dasselbe Motiv im Sekundenabstand – sind
    # verschiedene Aufnahmen und gehören beide ins Archiv.
    gruppen = finden(archiv, nur_sichere=True)
    ausgenommen = ausnahmen_lesen(archiv)
    vorschlaege: list[Vorschlag] = []

    for nummer, gruppe in enumerate(gruppen, 1):
        if melden and (nummer % 25 == 0 or nummer == len(gruppen)):
            melden(nummer, len(gruppen))

        # **Eine Bearbeitung in der Gruppe sperrt die ganze Gruppe.**
        # »-EFFECTS«, »-bearbeitet«: Da hat jemand einen Filter
        # angewandt. Für den Fingerabdruck sieht das aus wie dasselbe
        # Bild, ist aber eine eigene Entscheidung – wie ein Zuschnitt.
        # Welche Fassung dann »besser« ist, kann das Programm nicht
        # wissen, und raten darf es an dieser Stelle nicht.
        if any(ist_bearbeitet(pfad) for pfad in gruppe):
            continue

        fassungen = []
        for pfad in gruppe:
            datei = archiv / pfad
            if datei.is_file():
                fassungen.append((pfad, fassung_von(datei)))
        if len(fassungen) < 2:
            continue

        # **Paarweise, und nur wo jedes Paar dasselbe sagt.** Bei drei
        # Fassungen muss die beste gegen *jede* andere gewinnen; sonst
        # ist die Gruppe uneinheitlich und bleibt in Ruhe.
        beste = max(fassungen, key=lambda f: (f[1].pixel, f[1].bytes))
        einig = True
        schlechtere = []
        for pfad, fassung in fassungen:
            if pfad == beste[0]:
                continue
            urteil = vergleichen(beste[1], fassung)
            if urteil is not Urteil.LINKS:
                einig = False
                break
            schlechtere.append((pfad, fassung))
        if not einig:
            continue

        for pfad, fassung in schlechtere:
            if pfad in ausgenommen:
                continue
            vorschlaege.append(Vorschlag(
                behalten=beste[0], ablegen=pfad,
                grund=in_worten(Urteil.LINKS, beste[1], fassung),
                abstand=_abstand(beste[1], fassung)))

    # **Die knappsten zuerst.** Wer nach zwanzig Bildern aufhört, hat
    # dann die zwanzig heikelsten gesehen und nicht zwanzig beliebige.
    vorschlaege.sort(key=lambda v: v.abstand)
    return vorschlaege, len(gruppen)


def _abstand(besser, schlechter) -> float:
    """Wie weit die beiden Fassungen auseinanderliegen – 0 heißt knapp.

    Bei verschiedener Pixelzahl zählt deren Verhältnis, sonst das der
    Dateigrößen. Beides ist dieselbe Frage: Wie sicher ist die
    Entscheidung?
    """
    if besser.pixel != schlechter.pixel and schlechter.pixel:
        return besser.pixel / schlechter.pixel - 1
    if not schlechter.bytes:
        return 0.0
    return besser.bytes / schlechter.bytes - 1


def _zusammenfuehren(bestand: Bestand, behalten_id: int,
                     ablegen_id: int) -> None:
    """Alben, Schlagwörter und Fundorte der abgelegten Zeile retten.

    **Sonst verliert man mit der Datei auch ihre Zuordnungen.** Die
    schlechtere Fassung kann in einem Album stehen, in dem die bessere
    nicht steht – etwa weil sie aus einem anderen Takeout stammt. Wer
    sie wegräumt, ohne das mitzunehmen, räumt stillschweigend ein
    Album leer.
    """
    for tabelle, spalten in (
            ("bild_album", "bild_id, album_id"),
            ("fundort", "bild_id, quelle, pfad")):
        uebrige = spalten.replace("bild_id, ", "")
        bestand.db.execute(
            f"INSERT OR IGNORE INTO {tabelle} (bild_id, {uebrige}) "
            f"SELECT ?, {uebrige} FROM {tabelle} WHERE bild_id = ?",
            (behalten_id, ablegen_id))
    bestand.db.execute(
        "INSERT OR IGNORE INTO bild_schlagwort "
        "  (bild_id, schlagwort_id, quelle, sicherheit) "
        "SELECT ?, schlagwort_id, quelle, sicherheit "
        "FROM bild_schlagwort WHERE bild_id = ?",
        (behalten_id, ablegen_id))


#: Welche Spalten einer Bildzeile der Rückweg braucht.
#: **Der Fingerabdruck gehört dazu.** Er fehlte im ersten Entwurf, und
#: die Folge war still und böse: Eine wiederhergestellte Zeile ohne
#: Fingerabdruck fällt aus der Doppelgängersuche heraus. Nach dem
#: Rückweg am 04.12.2026 fand der nächste Lauf nur noch 185 Gruppen
#: statt 1.332 – die zurückgeholten Bilder waren für ihn unsichtbar,
#: und nichts hat das gemeldet.
SPALTEN = ("groesse", "pruefsumme", "pfad", "aufgenommen", "breite",
           "laenge", "titel", "beschreibung", "favorit", "papierkorb",
           "archiviert", "fingerabdruck")


def _zeile_lesen(bestand: Bestand, pfad: str) -> dict | None:
    """Alles, was zu dieser Datei in der Datenbank steht."""
    zeile = bestand.db.execute(
        f"SELECT {', '.join(SPALTEN)} FROM bild WHERE pfad = ?",
        (pfad,)).fetchone()
    if zeile is None:
        return None
    eintrag = dict(zip(SPALTEN, zeile))
    kennung = bestand.db.execute(
        "SELECT id FROM bild WHERE pfad = ?", (pfad,)).fetchone()[0]
    eintrag["alben"] = [n for (n,) in bestand.db.execute(
        "SELECT a.name FROM album a JOIN bild_album ba "
        "ON ba.album_id = a.id WHERE ba.bild_id = ?", (kennung,))]
    eintrag["schlagworte"] = [
        (n, q, s) for n, q, s in bestand.db.execute(
            "SELECT s.name, bs.quelle, bs.sicherheit FROM schlagwort s "
            "JOIN bild_schlagwort bs ON bs.schlagwort_id = s.id "
            "WHERE bs.bild_id = ?", (kennung,))]
    return eintrag


def _zeile_schreiben(bestand: Bestand, eintrag: dict) -> None:
    """Eine Zeile aus dem Protokoll wiederherstellen."""
    werte = [eintrag.get(spalte) for spalte in SPALTEN]
    bestand.db.execute(
        f"INSERT OR IGNORE INTO bild ({', '.join(SPALTEN)}) "
        f"VALUES ({', '.join('?' * len(SPALTEN))})", werte)
    kennung = bestand.db.execute(
        "SELECT id FROM bild WHERE pfad = ?",
        (eintrag.get("pfad"),)).fetchone()
    if kennung is None:
        return
    for name in eintrag.get("alben") or []:
        bestand.album_zuordnen(kennung[0], name)
    for name, quelle, sicherheit in eintrag.get("schlagworte") or []:
        bestand.schlagwort_setzen(kennung[0], name, quelle=quelle,
                                  sicherheit=sicherheit)


def ausfuehren(archiv: Path, vorschlaege: list[Vorschlag]) -> tuple[int, list[str]]:
    """Die Vorschläge umsetzen: verschieben, zusammenführen, protokollieren.

    Jeder Zug wird **einzeln** protokolliert, und zwar bevor die
    Datenbankzeile fällt. Bricht der Lauf mittendrin ab, lässt sich
    alles bis dahin mit :func:`zurueck` zurückholen.
    """
    if not vorschlaege:
        return 0, []

    papierkorb = archiv / ABGELEGT
    papierkorb.mkdir(parents=True, exist_ok=True)
    protokoll = archiv / PROTOKOLL
    lauf = datetime.now().isoformat(timespec="seconds")

    getan, misslungen = 0, []
    with Bestand(archiv) as bestand, protokoll.open("a", encoding="utf-8") as mit:
        nach_pfad = bestand.kennungen_nach_pfad()
        for vorschlag in vorschlaege:
            quelle = archiv / vorschlag.ablegen
            ziel = papierkorb / vorschlag.ablegen
            if not quelle.is_file():
                misslungen.append(f"{vorschlag.ablegen}: nicht mehr da")
                continue
            try:
                ziel.parent.mkdir(parents=True, exist_ok=True)
                mit.write(json.dumps({
                    "lauf": lauf, "abgelegt": vorschlag.ablegen,
                    "behalten": vorschlag.behalten,
                    "grund": vorschlag.grund,
                    # **Die ganze Zeile, nicht nur der Pfad.** Ein
                    # erster Entwurf merkte sich nur, welche Datei wohin
                    # wanderte. Der Rückweg holte die Dateien dann zwar
                    # zurück, aber die Datenbankzeilen nicht – am
                    # 03.12.2026 lagen danach 1.159 Fotos auf der Platte
                    # und waren in der Oberfläche unsichtbar. Ein
                    # Rückweg, der einen widersprüchlichen Zustand
                    # hinterlässt, ist keiner.
                    "zeile": _zeile_lesen(bestand, vorschlag.ablegen),
                }, ensure_ascii=False) + "\n")
                mit.flush()
                shutil.move(str(quelle), str(ziel))
            except OSError as fehler:
                misslungen.append(f"{vorschlag.ablegen}: {fehler}")
                continue

            behalten_id = nach_pfad.get(vorschlag.behalten)
            ablegen_id = nach_pfad.get(vorschlag.ablegen)
            if behalten_id and ablegen_id:
                _zusammenfuehren(bestand, behalten_id, ablegen_id)
                bestand.db.execute("DELETE FROM bild WHERE id = ?",
                                   (ablegen_id,))
            getan += 1
        bestand.sichern()
    return getan, misslungen


def zurueck(archiv: Path, nur: set[str] | None = None
            ) -> tuple[int, list[str]]:
    """Zurückholen, was abgelegt wurde – alles oder nur Bestimmtes.

    ``nur`` nennt die Pfade, die zurück sollen. **Dafür gibt es einen
    praktischen Grund:** Wer tausend Entscheidungen durchblättert und
    bei dreißig widerspricht, will diese dreißig zurück – und nicht
    alles, nur um dann wieder von vorn aufzuräumen. Ohne ``nur`` gilt
    weiterhin: alles.

    Zurückgeholte Einträge verschwinden aus dem Protokoll und wandern
    in ``…-zurueckgeholt.jsonl``. So bleibt nachvollziehbar, was
    rückgängig gemacht wurde, und ein späteres ``--zurueck`` versucht
    es nicht erneut.
    """
    protokoll = archiv / PROTOKOLL
    if not protokoll.exists():
        return 0, ["Es gibt kein Protokoll – hier wurde nichts abgelegt."]

    zurueckgeholt, misslungen = 0, []
    geschafft: list[dict] = []
    zeilen = [json.loads(z) for z in
              protokoll.read_text("utf-8").splitlines() if z.strip()]

    with Bestand(archiv) as bestand:
        for eintrag in reversed(zeilen):
            if nur is not None and eintrag["abgelegt"] not in nur:
                continue
            quelle = archiv / ABGELEGT / eintrag["abgelegt"]
            ziel = archiv / eintrag["abgelegt"]
            if not quelle.is_file():
                continue
            if ziel.exists():
                misslungen.append(
                    f"{eintrag['abgelegt']}: Platz schon belegt")
                continue
            try:
                ziel.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(quelle), str(ziel))
            except OSError as fehler:
                misslungen.append(f"{eintrag['abgelegt']}: {fehler}")
                continue
            # **Die Zeile gehört zur Datei.** Ohne sie liegt das Bild
            # zwar wieder da, ist in der Oberfläche aber unsichtbar.
            if eintrag.get("zeile"):
                _zeile_schreiben(bestand, eintrag["zeile"])
            elif not _notduerftig(bestand, archiv, ziel,
                                  eintrag.get("behalten")):
                misslungen.append(
                    f"{eintrag['abgelegt']}: Datei zurück, Zeile nicht")
            geschafft.append(eintrag)
            zurueckgeholt += 1
        bestand.sichern()

    if zurueckgeholt:
        _protokoll_fortschreiben(archiv, zeilen, geschafft)
    return zurueckgeholt, misslungen


def _protokoll_fortschreiben(archiv: Path, alle: list[dict],
                             geholt: list[dict]) -> None:
    """Das Zurückgeholte aus dem Protokoll nehmen und beiseitelegen.

    **Zwei Dateien statt einer Umbenennung.** Der erste Entwurf
    benannte das ganze Protokoll um, sobald irgendetwas zurückkam –
    beim Zurückholen einzelner Dateien hätte das den Rest der
    Einträge mitgenommen, und der Papierkorb wäre voller Dateien
    ohne Protokoll gewesen.
    """
    protokoll = archiv / PROTOKOLL
    geholte_pfade = {e["abgelegt"] for e in geholt}
    rest = [e for e in alle if e["abgelegt"] not in geholte_pfade]

    beiseite = protokoll.with_name(protokoll.stem + "-zurueckgeholt.jsonl")
    with beiseite.open("a", encoding="utf-8") as mit:
        for eintrag in geholt:
            mit.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    if rest:
        protokoll.write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rest),
            "utf-8")
    else:
        # Nichts mehr abgelegt – das Protokoll hat seinen Zweck erfüllt.
        protokoll.unlink()


def _notduerftig(bestand: Bestand, archiv: Path, datei: Path,
                 partner: str | None) -> bool:
    """Eine Zeile anlegen, wenn das Protokoll keine mitbringt.

    **Für Protokolle von vor dieser Fassung.** Die kannten nur Pfade;
    nach dem Rückweg lagen die Dateien wieder da und waren in der
    Oberfläche unsichtbar. Hier wird nachgeholt, was geht: Größe und
    Prüfsumme aus der Datei selbst, Alben und Schlagwörter von der
    Fassung, zu deren Gunsten abgelegt worden war – es ist dieselbe
    Aufnahme, also gehören ihr dieselben Zuordnungen.

    Das Aufnahmedatum fehlt danach noch; ``wolkenernte datum`` trägt
    es nach. Vollständig ist nur der neue Weg.
    """
    from .archiv import _pruefsumme

    try:
        groesse = datei.stat().st_size
        summe = _pruefsumme(datei)
    except OSError:
        return False
    pfad = str(datei.relative_to(archiv))
    kennung = bestand.bild_merken(groesse, summe, pfad=pfad)

    # **Ohne Fingerabdruck ist das Bild für die Doppelgängersuche
    # unsichtbar.** Er lässt sich aus der Datei selbst nachrechnen,
    # also wird er es hier auch.
    from .aehnlich import fingerabdruck

    abdruck = fingerabdruck(datei)
    if abdruck is not None:
        bestand.fingerabdruck_merken(kennung, abdruck)

    if not partner:
        return True

    partnerzeile = bestand.db.execute(
        "SELECT id FROM bild WHERE pfad = ?", (partner,)).fetchone()
    if partnerzeile is None:
        return True
    for tabelle, spalte in (("bild_album", "album_id"),
                            ("bild_schlagwort", "schlagwort_id")):
        weiteres = (", quelle, sicherheit"
                    if tabelle == "bild_schlagwort" else "")
        bestand.db.execute(
            f"INSERT OR IGNORE INTO {tabelle} (bild_id, {spalte}{weiteres}) "
            f"SELECT ?, {spalte}{weiteres} FROM {tabelle} WHERE bild_id = ?",
            (kennung, partnerzeile[0]))
    return True


def bericht(archiv: Path, *, wirklich: bool = False,
            rueckgaengig: bool = False, ansehen: bool = False) -> int:
    """Der Befehl ``wolkenernte fassungen``."""
    from .bestandsliste import umfang

    if rueckgaengig:
        zahl, fehler = zurueck(archiv)
        print(f"{zahl} Dateien zurückgeholt.")
        for zeile in fehler[:10]:
            print(f"  {zeile}")
        if zahl:
            print("\nDie Datenbankzeilen kommen damit nicht zurück – "
                  "ein »wolkenernte erfassen« trägt sie nach.")
        return 0

    if not (archiv / ORT).exists():
        print(f"{archiv} hat keine Datenbank – erst erfassen.")
        return 1

    print(f"Mehrfache Fassungen in {archiv}")
    if not wirklich:
        print("Probelauf – es wird nichts verschoben. "
              "Mit --wirklich ablegen.")

    def melden(nummer: int, gesamt: int) -> None:
        print(f"  {nummer}/{gesamt} Gruppen angesehen", end="\r", flush=True)

    vorschlaege, gruppen = planen(archiv, melden=melden)
    print(" " * 44, end="\r")
    print(f"  {gruppen} Gruppen derselben Aufnahme")
    print(f"  {len(vorschlaege)} Fassungen könnten weg")

    if not vorschlaege:
        print("\nNichts eindeutig Schlechteres gefunden.")
        return 0

    frei = sum((archiv / v.ablegen).stat().st_size
               for v in vorschlaege if (archiv / v.ablegen).is_file())
    print(f"  {umfang(frei)} würden frei")

    ausgenommen = ausnahmen_lesen(archiv)
    if ausgenommen:
        print(f"  {len(ausgenommen)} von Hand ausgenommen "
              f"(stehen in {AUSGENOMMEN})")

    if ansehen:
        try:
            from .fenster.fassungen import durchsehen
        except ImportError:
            print("\nZum Durchblättern wird PySide6 gebraucht.")
            return 1
        from PySide6.QtWidgets import QApplication

        anwendung = QApplication.instance() or QApplication([])
        zahl, geholt = durchsehen(archiv, vorschlaege)
        del anwendung
        print(f"\n  {zahl} Fassungen von Hand ausgenommen"
              f"{f', {geholt} davon zurückgeholt' if geholt else ''}.")
        print(f"  Die Ausnahmen stehen in {AUSGENOMMEN} und werden "
              f"künftig übergangen.")
        return 0

    print("\n  Die knappsten Fälle (dort ist die Entscheidung am "
          "unsichersten):")
    for vorschlag in vorschlaege[:5]:
        print(f"    {vorschlag}")
    print("\n  Zum Durchblättern mit Bildern: --ansehen")

    if not wirklich:
        print(f"\nNichts geändert. Mit --wirklich ablegen "
              f"(nach {ABGELEGT}, rückholbar mit --zurueck).")
        return 0

    getan, misslungen = ausfuehren(archiv, vorschlaege)
    print(f"\n  {getan} Fassungen nach {ABGELEGT} gelegt.")
    if misslungen:
        print(f"  {len(misslungen)} nicht:")
        for zeile in misslungen[:8]:
            print(f"    {zeile}")
    print(f"  Gelöscht wurde nichts. »--zurueck« holt alles zurück; "
          f"wer Platz braucht, leert {ABGELEGT} selbst.")
    return 0
