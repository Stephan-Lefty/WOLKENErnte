#!/usr/bin/env python3
"""Bilder aus Takeout-Archiven und Ordnern in ein Archiv übernehmen.

    python3 werkzeuge/ernten.py <Ziel> <Quelle> [<Quelle> ...]

Eine Quelle ist entweder ein Ordner mit Takeout-ZIP-Dateien oder ein
ausgepackter Bestand. Was das ist, erkennt das Werkzeug selbst.

**Die Reihenfolge der Quellen entscheidet.** Was zuerst kommt, gewinnt:
Der erste Fund eines Inhalts wird geschrieben, alle weiteren gelten als
Doppelgänger. Deshalb gehört die Quelle mit den besseren Metadaten nach
vorn.

Dieses Werkzeug ist der Vorläufer dessen, was später die Oberfläche tut.
Es **löscht nichts** – die Quellen bleiben unangetastet.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path

from .archiv import uebernehmen
from .lokal import (
    MEDIEN,
    Ordner,
    exif_datum,
    jahr_aus_ordner,
)
from .metadaten import Angaben, MetadatenFehler, aus_json
from .nachweis import archiv_kennungen
from .takeout import Archiv as Takeout
from .takeout import TakeoutFehler
from .wolke import Wolke
from .zuordnung import Zuordnung, zuordnen


def ist_wolke(angabe: str) -> bool:
    """Ob die Angabe einen Wolkenzugang meint statt eines Ordners.

    rclones Schreibweise: ``meinewolke:`` oder ``meinewolke:Fotos/2024``.
    Ein Doppelpunkt vor dem ersten Schrägstrich – so unterscheidet
    rclone es selbst, und so ist es für jeden erkennbar, der schon
    einmal mit rclone gearbeitet hat.

    Ein Windows-Laufwerksbuchstabe fällt nicht darunter:
    Der Name eines Zugangs ist länger als ein Zeichen.
    """
    vorne = angabe.split("/", 1)[0]
    return ":" in vorne and len(vorne.split(":", 1)[0]) > 1


def quelle_oeffnen(angabe: str | Path, dienst=None, *,
                   mit_unterordnern: bool = True):
    """Ein Takeout-Bestand, ein Ordner oder ein Wolkenzugang.

    ``dienst`` ist ein laufender rclone-Dienst; ohne ihn lässt sich
    keine Wolke öffnen. ``mit_unterordnern`` gilt nur für Wolken – bei
    einem Ordner auf der Platte gibt es die Frage nicht.
    """
    # **Eine fertig gebaute Quelle wird durchgereicht.** Das Handy
    # baut sich seine selbst, weil es nur eine Auswahl ernten will.
    if not isinstance(angabe, (str, Path)):
        return angabe, getattr(angabe, "art", "vorbereitete Quelle")

    if isinstance(angabe, str) and ist_wolke(angabe):
        if dienst is None:
            raise TakeoutFehler(
                f"{angabe} ist ein Wolkenzugang, aber rclone läuft nicht."
            )
        zugang, _, unterordner = angabe.partition(":")
        return (Wolke(dienst, zugang, unterordner,
                      mit_unterordnern=mit_unterordnern),
                "Wolkenzugang")

    pfad = Path(angabe)
    if pfad.is_dir() and any(p.suffix.lower() == ".zip" for p in pfad.iterdir()):
        return Takeout.aus_ordner(pfad), "Takeout-Archive"
    # **Auch eine einzelne ZIP-Datei.** Das ist das Erste, was man
    # probiert, und vorher fiel der Pfad bis hierher durch und endete
    # in »ist kein Ordner« – einer Meldung, die etwas Falsches behauptet.
    # Die Geschwisterteile holt `aus_datei` selbst dazu.
    if pfad.is_file() and pfad.suffix.lower() == ".zip":
        return Takeout.aus_datei(pfad), "Takeout-Archive"
    return Ordner(pfad), "ausgepackter Ordner"


def angaben_ermitteln(quelle, zuordnung: Zuordnung) -> Angaben:
    """Datum und Ort eines Bildes, auf drei Wegen.

    1. Aus der Metadatendatei, wenn es eine gibt – die ist am
       verlässlichsten, weil Google beim Hochladen das EXIF beschneidet.
    2. Aus dem EXIF im Bild selbst.
    3. Aus der Jahreszahl im Ordnernamen. Grob, aber besser als nichts:
       Ein Bild aus »Photos from 2019« gehört ins Jahr 2019, auch wenn
       Monat und Tag unbekannt bleiben.
    """
    if zuordnung.metadaten:
        try:
            angaben = aus_json(quelle.lesen(zuordnung.metadaten),
                               sicher=zuordnung.sicher)
            if angaben.aufgenommen or not zuordnung.sicher:
                return angaben
        except (MetadatenFehler, Exception):
            angaben = Angaben()
    else:
        angaben = Angaben()

    eintrag = quelle.eintrag(zuordnung.medium)
    if eintrag is not None and eintrag.groesse < 80_000_000:
        try:
            zeit = exif_datum(quelle.lesen(zuordnung.medium))
        except Exception:
            zeit = None
        if zeit:
            return Angaben(titel=angaben.titel, beschreibung=angaben.beschreibung,
                           aufgenommen=zeit, favorit=angaben.favorit,
                           papierkorb=angaben.papierkorb,
                           archiviert=angaben.archiviert)

    jahr = jahr_aus_ordner(zuordnung.medium)
    if jahr:
        # Der 1. Januar als Platzhalter: Das Jahr stimmt, der Tag nicht.
        # Besser als "ohne-datum", denn die Jahresordnung trägt bereits.
        return Angaben(titel=angaben.titel, beschreibung=angaben.beschreibung,
                       aufgenommen=datetime(jahr, 1, 1, tzinfo=timezone.utc),
                       favorit=angaben.favorit, papierkorb=angaben.papierkorb,
                       archiviert=angaben.archiviert)
    return angaben


@dataclass(frozen=True)
class Ernteergebnis:
    """Was ein Erntelauf zusammengenommen gebracht hat.

    **Weil ``ernten`` einen Rückgabewert für die Kommandozeile liefert
    und keine Zahl.** Der ist ``0`` für »gelaufen« – und genau diese
    Null stand bis zum 02.12.2026 im Fenster unter »Geholt:«, auch bei
    einem Lauf, der 338 Bilder geholt hatte. Die Zeile hat nie eine
    echte Zahl gezeigt.
    """

    uebernommen: int = 0
    doppelt: int = 0
    bytes_geschrieben: int = 0

    def __str__(self) -> str:
        teile = [f"{self.uebernommen} Bilder übernommen"]
        if self.doppelt:
            teile.append(f"{self.doppelt} Doppelgänger übergangen")
        teile.append(f"{self.bytes_geschrieben / 1e9:.2f} GB")
        return ", ".join(teile)


def ernten_mit_bilanz(ziel: Path,
                      quellen: list[str | Path]) -> Ernteergebnis:
    """Wie :func:`ernten`, gibt aber die Zahlen zurück statt eines Codes."""
    ergebnis: list[Ernteergebnis] = []
    ernten(ziel, quellen, _ergebnis=ergebnis)
    return ergebnis[0] if ergebnis else Ernteergebnis()


def ernten(ziel: Path, quellen: list[str | Path], *,
           _ergebnis: list | None = None) -> int:
    gesehen: set[tuple[int, int]] = set()
    gesamt_uebernommen = gesamt_doppelt = gesamt_bytes = 0
    t_start = time.time()

    # rclone nur starten, wenn wirklich eine Wolke dabei ist. Wer aus
    # einem Ordner erntet, soll es nicht installiert haben müssen.
    dienst = None
    if any(isinstance(q, str) and ist_wolke(q) for q in quellen):
        from .rclone import Dienst, RcloneFehler
        from .zugang import konfiguration, kennwort_vom_terminal
        try:
            dienst = Dienst.starten(
                konfiguration(), kennwort_holen=kennwort_vom_terminal)
        except RcloneFehler as fehler:
            print(f"{fehler}")
            return 1

    try:
        return _ernten(ziel, quellen, dienst, gesehen, t_start,
                       _ergebnis)
    finally:
        if dienst is not None:
            dienst.beenden()


def _ernten(ziel: Path, quellen, dienst, gesehen, t_start,
            sammeln: list | None = None) -> int:
    gesamt_uebernommen = gesamt_doppelt = gesamt_bytes = 0

    # Für den Abgleich zwischen den Quellen: alle Größen, die irgendwo
    # vorkommen. Nur wo Größen zusammenfallen, muss gerechnet werden.
    alle_groessen: set[int] = set()
    geoeffnet = []
    for pfad in quellen:
        quelle, art = quelle_oeffnen(pfad, dienst)
        geoeffnet.append((pfad, quelle, art))
        for e in quelle:
            if e.quelle.suffix.lower() in MEDIEN or e.pfad.lower().endswith(
                tuple(MEDIEN)
            ):
                alle_groessen.add(e.groesse)

    # **Was schon im Archiv liegt, gilt als gesehen.**
    #
    # Ohne das kam dasselbe Bild aus zwei Clouds zweimal ins Archiv:
    # Innerhalb *eines* Laufs erkennt ``gesehen`` die Doppelgänger, aber
    # jeder Aufruf begann mit einer leeren Menge, und der zweite Weg -
    # »liegt schon unter diesem Namen« - greift nur bei gleichem
    # Dateinamen. Coast.jpg aus der einen Cloud und IMG_0001.jpg aus
    # der anderen sind derselbe Inhalt und landeten beide im Archiv.
    #
    # Gerechnet wird nur, wo eine Größe überhaupt zusammenfällt - über
    # ein gewachsenes Archiv wäre alles andere Minuten für nichts.
    if ziel.is_dir() and alle_groessen:
        vorher = len(gesehen)
        gesehen.update(archiv_kennungen(ziel, nur_groessen=alle_groessen))
        if len(gesehen) > vorher:
            print(f"  {len(gesehen) - vorher} Inhalte liegen schon im Archiv")

    for pfad, quelle, art in geoeffnet:
        name = pfad.name if isinstance(pfad, Path) else str(pfad)
        print(f"\n=== {name}  ({art}) ===")
        if isinstance(quelle, Wolke):
            print(f"  {len(quelle)} Dateien in {quelle.wurzel}")

        if isinstance(quelle, Ordner):
            t0 = time.time()
            anzahl = quelle.pruefsummen_rechnen(
                zusatzgroessen=alle_groessen,
                fortschritt=lambda n, g: (
                    print(f"  Prüfsummen {n}/{g}", end="\r", flush=True)
                    if n % 500 == 0 else None
                ),
            )
            print(f"  Prüfsummen für {anzahl} Dateien in {time.time()-t0:.0f}s")

        medien, jsons = [], set()
        for e in quelle:
            name = e.pfad.rsplit("/", 1)[-1] if "/" in e.pfad else e.pfad
            endung = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if endung == ".json":
                jsons.add(e.pfad)
            elif endung in MEDIEN:
                medien.append(e.pfad)

        zuordnungen = zuordnen(medien, jsons)
        sicher = sum(1 for z in zuordnungen if z.sicher and z.metadaten)
        print(f"  {len(medien)} Medien, {len(jsons)} Metadatendateien, "
              f"{sicher} sicher zugeordnet")

        t0 = time.time()
        bilanz = uebernehmen(
            quelle, zuordnungen,
            lambda z: angaben_ermitteln(quelle, z),
            ziel, gesehen=gesehen,
            fortschritt=lambda n, name: (
                print(f"  {n}/{len(zuordnungen)}  {name[:50]:<50}",
                      end="\r", flush=True) if n % 100 == 0 else None
            ),
        )
        print(f"  {bilanz}                                        ")
        if bilanz.fehler:
            print(f"  Fehler ({len(bilanz.fehler)}):")
            for zeile in bilanz.fehler[:5]:
                print(f"    {zeile}")

        gesamt_uebernommen += bilanz.uebernommen
        gesamt_doppelt += bilanz.doppelt
        gesamt_bytes += bilanz.bytes_geschrieben
        if hasattr(quelle, "schliessen"):
            quelle.schliessen()

    print(f"\n=== Zusammen ===")
    print(f"  {gesamt_uebernommen} Bilder übernommen, "
          f"{gesamt_doppelt} Doppelgänger übergangen")
    print(f"  {gesamt_bytes/1e9:.2f} GB in {(time.time()-t_start)/60:.1f} Minuten")
    print(f"  Ziel: {ziel}")
    if sammeln is not None:
        sammeln.append(Ernteergebnis(gesamt_uebernommen, gesamt_doppelt,
                                     gesamt_bytes))
    return 0
