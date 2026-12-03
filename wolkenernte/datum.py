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
import re
from datetime import date, datetime, timezone
from pathlib import Path

from . import lokal
from .bestand import ORT

#: Wie viel vom Dateianfang für das EXIF gelesen wird, bevor der Rest
#: drankommt. Dieselbe Größe wie in :mod:`uhrzeit`; bei den meisten
#: Bildern steht alles Nötige in den ersten Kilobytes.
KOPF = 256 * 1024


#: Namensanfänge, hinter denen eine Datumsangabe folgen darf.
#:
#: **Verankert, nicht freihändig.** Dieses Projekt hat sich an
#: Dateinamen schon einmal verbrannt: Ein Muster, das ``_<Ziffern>``
#: entfernte, machte aus ``IMG_20210110_113920`` den Stamm ``img`` –
#: damit hätte jedes Kamerabild denselben gehabt. Deshalb hier ein
#: bekanntes Präfix **und** genau acht Ziffern **und** ein plausibles
#: Datum. »Irgendwo stehen Zahlen« genügt nicht.
#:
#: Alle Präfixe sind am 03.12.2026 an echten Dateien eines Android-
#: Telefons beobachtet worden, bis auf ``PXL`` (Google Pixel) und
#: ``MVIMG`` (Motion Photo), die derselben Konvention folgen.
NAMENSPRAEFIXE = ("IMG", "VID", "PANO", "PXL", "MVIMG",
                  "Screenshot", "Screenrecord", "screen")

_NAMENSMUSTER = re.compile(
    r"^(?:" + "|".join(NAMENSPRAEFIXE) + r")"
    r"[-_]?(\d{4})(\d{2})(\d{2})"
    r"(?:[-_](\d{2})(\d{2})(\d{2}))?",
    re.IGNORECASE)

#: Kein Datum vor diesem Jahr – davor gab es keine Digitalkameras mit
#: solchen Namen, und eine Zahlenfolge wäre dann etwas anderes.
FRUEHESTES_JAHR = 1995


def zeit_aus_namen(name: str, *, heute: date | None = None) -> datetime | None:
    """Den Aufnahmezeitpunkt aus dem Dateinamen – wenn er dort steht.

    **Ein schwächeres Zeichen als EXIF**, und deshalb nur auf
    ausdrücklichen Wunsch (``--auch-dateinamen``). Ein Name lässt sich
    umbenennen; bei einem Bildschirmfoto ist es der Zeitpunkt der
    Aufnahme *des Bildschirms*, und bei einem WhatsApp-Bild der Tag
    des Empfangs, nicht der Aufnahme.

    **Ohne Uhrzeit wird 12:00 angenommen, nicht Mitternacht.** Ein
    Datum um 00:00 machte in diesem Projekt schon einmal fast jedes
    Bild zur »Nachtaufnahme« – 1.465 Bilder trugen nur ein Datum, und
    das stand als Mitternacht in der Zeitzone daneben. Mittag ist für
    »irgendwann an diesem Tag« die am wenigsten falsche Annahme.
    """
    treffer = _NAMENSMUSTER.match(name)
    if treffer is None:
        return None
    jahr, monat, tag = (int(treffer.group(n)) for n in (1, 2, 3))
    grenze = heute or date.today()
    if not FRUEHESTES_JAHR <= jahr <= grenze.year:
        return None
    stunde, minute, sekunde = (
        (int(treffer.group(n)) for n in (4, 5, 6))
        if treffer.group(4) else (12, 0, 0))
    try:
        gefunden = datetime(jahr, monat, tag, stunde, minute, sekunde)
    except ValueError:
        return None          # 32. Februar und dergleichen
    if gefunden.date() > grenze:
        return None          # aus der Zukunft kommt kein Foto
    return gefunden.astimezone()


@dataclass(frozen=True)
class Nachtrag:
    """Ein Bild, dessen Datum sich aus ihm selbst ergibt."""

    bild_id: int
    pfad: str
    zeit: datetime
    """Mit Zeitzone – die Ortszeit der Kamera, so wie EXIF sie meint."""

    woher: str = "EXIF"
    """``EXIF`` oder ``Dateiname`` – das Zweite ist das schwächere
    Zeichen und wird im Bericht getrennt ausgewiesen."""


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


def durchsehen(archiv: Path, *, melden=None,
               auch_dateinamen: bool = False) -> tuple[list[Nachtrag], int]:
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
        woher = "EXIF"
        if zeit is None and auch_dateinamen:
            zeit = zeit_aus_namen(datei.name)
            woher = "Dateiname"
        if zeit is not None:
            gefunden.append(Nachtrag(int(bild_id), pfad, zeit, woher))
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


def bericht(archiv: Path, *, wirklich: bool = False,
            auch_dateinamen: bool = False) -> int:
    """Der Befehl ``wolkenernte datum``."""
    print(f"Fehlende Aufnahmedaten in {archiv}")
    if auch_dateinamen:
        print("Auch Dateinamen werden ausgewertet – das schwächere "
              "Zeichen.")
    if not wirklich:
        print("Probelauf – es wird nichts geschrieben. "
              "Mit --wirklich eintragen.")

    def melden(nummer: int, gesamt: int) -> None:
        print(f"  {nummer}/{gesamt} durchgesehen", end="\r", flush=True)

    gefunden, ohne_datum = durchsehen(archiv, melden=melden,
                                      auch_dateinamen=auch_dateinamen)
    print(" " * 40, end="\r")

    if not ohne_datum:
        print("  Jedes Bild hat ein Aufnahmedatum. Nichts zu tun.")
        return 0

    aus_exif = [e for e in gefunden if e.woher == "EXIF"]
    aus_namen = [e for e in gefunden if e.woher == "Dateiname"]
    stumm = ohne_datum - len(gefunden)
    print(f"  {ohne_datum} Bilder ohne Aufnahmedatum")
    print(f"  {len(aus_exif)} davon tragen eines im EXIF")
    if auch_dateinamen:
        print(f"  {len(aus_namen)} tragen eines im Dateinamen")
    print(f"  {stumm} tragen nirgends eines")
    if not auch_dateinamen and stumm:
        print("  (mit --auch-dateinamen wird zusätzlich der Dateiname "
              "ausgewertet)")

    # **Getrennt gezeigt, nicht zusammengerührt.** Wer nachsehen will,
    # ob er dem schwächeren Zeichen traut, muss es einzeln sehen.
    for titel, liste in (("aus dem EXIF", aus_exif),
                         ("aus dem Dateinamen", aus_namen)):
        if liste:
            print(f"\n  Zum Beispiel {titel}:")
            for eintrag in liste[:5]:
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
