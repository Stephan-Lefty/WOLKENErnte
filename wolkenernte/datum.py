"""Fehlende Aufnahmedaten aus dem Bild selbst nachtragen.

**Wofür das gebraucht wird.** Bis 0.5.2 las ``erfassen`` den
Aufnahmezeitpunkt ausschließlich aus Googles JSON-Dateien. Wer aus
einer Quelle ohne solche Dateien erntete – einer selbst gepackten ZIP,
einem gewöhnlichen Ordner –, bekam seine Bilder korrekt in die
Jahresordner einsortiert und trotzdem **ohne Datum in der Datenbank**:
``ernten`` liest das EXIF, ``erfassen`` las es nicht. Die Dateien lagen
im richtigen Ordner und fehlten zugleich in jedem Zeitfilter.

Seit 0.5.3 fragt ``erfassen`` das Bild selbst. Für Archive, die den
Fehler schon haben, ist das zu spät – dieser Befehl holt es nach.

**Warum ein eigener Befehl und nicht einfach ``erfassen``.** Ein
``erfassen <Archiv> <Archiv>`` täte es zwar, legte dabei aber für
jedes Bild einen Fundort unter einer neuen Quelle an und machte aus
Ordnernamen womöglich Alben. Für eine Reparatur ist das zu grob. Hier
wird genau eine Spalte gefüllt, und nur dort, wo sie leer ist.

**Angefasst werden nur Zeilen ohne Datum.** Ein vorhandenes
Aufnahmedatum ist in jedem Fall besser begründet als eines, das wir
hier aus dem Bild lesen – es kam aus den Metadaten der Quelle. Nichts
wird überschrieben.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import lokal
from .bestand import ORT

#: Wie viel vom Dateianfang für das EXIF gelesen wird, bevor der Rest
#: drankommt. Dieselbe Größe wie in :mod:`uhrzeit`; bei den meisten
#: Bildern steht alles Nötige in den ersten Kilobytes.
KOPF = 256 * 1024


@dataclass(frozen=True)
class Nachtrag:
    """Ein Bild, dessen Datum sich aus ihm selbst ergibt."""

    bild_id: int
    pfad: str
    zeit: datetime
    """Mit Zeitzone – die Ortszeit der Kamera, so wie EXIF sie meint."""


def _zeit_lesen(datei: Path) -> datetime | None:
    """Den Aufnahmezeitpunkt aus dem Bild, mit Zeitzone.

    Gelesen über :func:`lokal.exif_datum`, also über **denselben Weg
    wie beim Ernten**. Eine zweite, eigene EXIF-Auswertung hieße, dass
    die Reparatur etwas anderes sieht als die Stelle, die sie
    richtigstellen soll.
    """
    try:
        with datei.open("rb") as offen:
            anfang = offen.read(KOPF)
            zeit = lokal.exif_datum(anfang)
            if zeit is None and len(anfang) == KOPF:
                zeit = lokal.exif_datum(anfang + offen.read())
    except OSError:
        return None
    return zeit


def durchsehen(archiv: Path, *, melden=None) -> tuple[list[Nachtrag], int]:
    """Alle Zeilen ohne Datum ansehen und fragen, was im Bild steht.

    Gibt die Fundstellen zurück und daneben, wie viele Zeilen ohne
    Datum es überhaupt gab – die Differenz ist das, was auch im Bild
    kein Datum trägt: Bildschirmfotos und Videos.

    **Nur die Zeilen ohne Datum werden gelesen**, nicht das ganze
    Archiv. Am eigenen Bestand sind das 2.137 Dateien statt 15.191.
    """
    import sqlite3

    ort = archiv / ORT
    if not ort.exists():
        return [], 0

    db = sqlite3.connect(f"file:{ort}?mode=ro", uri=True, timeout=10)
    try:
        zeilen = db.execute(
            "SELECT id, pfad FROM bild "
            "WHERE (aufgenommen IS NULL OR aufgenommen = '') "
            "  AND pfad IS NOT NULL AND pfad <> ''").fetchall()
    finally:
        db.close()

    gefunden: list[Nachtrag] = []
    for nummer, (bild_id, pfad) in enumerate(zeilen, 1):
        if melden and (nummer % 25 == 0 or nummer == len(zeilen)):
            melden(nummer, len(zeilen))
        datei = archiv / pfad
        if not datei.is_file():
            continue
        zeit = _zeit_lesen(datei)
        if zeit is not None:
            gefunden.append(Nachtrag(int(bild_id), pfad, zeit))
    return gefunden, len(zeilen)


def nachtragen(archiv: Path, nachtraege: list[Nachtrag]) -> int:
    """Die gefundenen Daten eintragen – nur, wo noch keines steht.

    Die Bedingung steht **auch im UPDATE**, nicht nur in der Abfrage
    davor. Zwischen Durchsehen und Schreiben kann ein anderer Lauf
    etwas Besseres eingetragen haben; eine Reparatur darf nichts
    überschreiben, was sie vorher nicht gesehen hat.
    """
    from .bestand import Bestand

    if not nachtraege:
        return 0

    bestand = Bestand(archiv)
    try:
        geaendert = 0
        for eintrag in nachtraege:
            zeiger = bestand.db.execute(
                "UPDATE bild SET aufgenommen = ? "
                "WHERE id = ? AND (aufgenommen IS NULL OR aufgenommen = '')",
                (eintrag.zeit.astimezone(timezone.utc).isoformat(),
                 eintrag.bild_id))
            geaendert += zeiger.rowcount
        bestand.db.commit()
    finally:
        bestand.db.close()
    return geaendert


def bericht(archiv: Path, *, wirklich: bool = False) -> int:
    """Der Befehl ``wolkenernte datum``."""
    print(f"Fehlende Aufnahmedaten in {archiv}")
    if not wirklich:
        print("Probelauf – es wird nichts geschrieben. "
              "Mit --wirklich eintragen.")

    def melden(nummer: int, gesamt: int) -> None:
        print(f"  {nummer}/{gesamt} durchgesehen", end="\r", flush=True)

    gefunden, ohne_datum = durchsehen(archiv, melden=melden)
    print(" " * 40, end="\r")

    if not ohne_datum:
        print("  Jedes Bild hat ein Aufnahmedatum. Nichts zu tun.")
        return 0

    stumm = ohne_datum - len(gefunden)
    print(f"  {ohne_datum} Bilder ohne Aufnahmedatum")
    print(f"  {len(gefunden)} davon tragen eines im EXIF")
    print(f"  {stumm} tragen auch dort keines "
          f"(Bildschirmfotos, Videos, bearbeitete Bilder)")

    if gefunden:
        print("\n  Zum Beispiel:")
        for eintrag in gefunden[:5]:
            print(f"    {eintrag.zeit:%d.%m.%Y %H:%M}  {eintrag.pfad}")

    if not wirklich:
        print("\nNichts geändert. Mit --wirklich eintragen.")
        return 0

    geaendert = nachtragen(archiv, gefunden)
    print(f"\n  {geaendert} Aufnahmedaten eingetragen.")
    if geaendert != len(gefunden):
        print(f"  {len(gefunden) - geaendert} übersprungen – dort stand "
              f"inzwischen schon ein Datum.")
    return 0
