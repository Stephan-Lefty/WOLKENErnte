#!/usr/bin/env python3
"""Schreibt alles, was nicht in die Bilddatei passt, in die Datenbank.

    python3 werkzeuge/erfassen.py <Archiv> <Quelle> [<Quelle> ...]

**Vor dem Löschen der Quellen laufen lassen.** Ortsangaben, Titel,
Beschreibungen, Favoriten und Albumzugehörigkeiten stehen ausschließlich
in den Metadatendateien des Takeouts beziehungsweise in dessen
Ordnernamen. Sind die Quellen weg, sind sie weg.

Das Werkzeug ändert an den Quellen nichts und an den Bildern im Archiv
auch nicht. Es legt nur ``<Archiv>/.wolkenernte/bestand.db`` an.
"""

from __future__ import annotations

import sys
import time
import zlib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from .archiv import OHNE_DATUM
from .archiv import medien as archiv_medien
from .bestand import Bestand
from .ernten import ist_wolke, quelle_oeffnen
from .lokal import MEDIEN, jahr_aus_ordner
from .metadaten import Angaben, MetadatenFehler, aus_json
from .zuordnung import zuordnen

#: Ordner, die kein Album sind – Googles eigene Fächer und unser eigenes.
#:
#: **``ohne-datum`` steht hier, seit das Archiv seine eigene Quelle sein
#: kann.** Wer `erfassen` über das Archiv laufen lässt, um von Hand
#: hineingelegte Bilder nachzutragen, bekäme sonst ein Album namens
#: »ohne-datum« mit dreihundert Bildern darin. Die Jahresordner fängt
#: die Jahresprüfung in :func:`albumname` ab; ``ohne-datum`` trägt keine
#: Jahreszahl und rutschte durch.
KEIN_ALBUM = {
    "archiv", "archivieren", "archive", "papierkorb", "bin", "trash",
    "failed videos", "takeout", "google fotos", "google photos",
    "gesperrter ordner", "locked folder", OHNE_DATUM,
}


def albumname(pfad: str) -> str | None:
    """Der Albumname aus dem Pfad – oder ``None``, wenn es keiner ist.

    Ein Jahresordner ist kein Album, und Googles eigene Fächer sind es
    auch nicht. Alles andere ist eines: »Nordsee 2023«, »Mein Viertel«.
    """
    teile = [t for t in pfad.replace("\\", "/").split("/")[:-1] if t]
    if not teile:
        return None
    name = teile[-1]
    if name.lower() in KEIN_ALBUM:
        return None
    # Ein reiner Jahresordner - aber "Nordsee 2023" bleibt ein Album.
    if jahr_aus_ordner(pfad) is not None:
        rest = name
        for wort in ("Fotos von", "Photos from", "Fotos del", "Foto da"):
            rest = rest.replace(wort, "")
        if not rest.strip(" -_0123456789"):
            return None
    return name


def _ist_medium(name: str) -> bool:
    return "." in name and "." + name.rsplit(".", 1)[-1].lower() in MEDIEN


def archiv_lesen(
    archiv: Path,
    melden: Callable[[int, int], None] | None = None,
    *,
    nur_groessen: set[int] | None = None,
) -> dict[tuple[int, int], str]:
    """Zu jedem Inhalt im Archiv der Pfad, unter dem er dort liegt.

    ``nur_groessen`` beschränkt auf die Größen, die in den Quellen
    überhaupt vorkommen – über ein gewachsenes Archiv ist das der
    Unterschied zwischen Sekunden und Minuten. Dieselbe Überlegung wie
    in :func:`wolkenernte.nachweis.archiv_kennungen`: Eine Datei
    anderer Größe kann keine der gesuchten sein.
    """
    bekannt: dict[tuple[int, int], str] = {}
    dateien = archiv_medien(archiv)
    if nur_groessen is not None:
        dateien = [p for p in dateien if _groesse(p) in nur_groessen]
    for nummer, pfad in enumerate(dateien, 1):
        if melden:
            melden(nummer, len(dateien))
        try:
            summe = 0
            with pfad.open("rb") as datei:
                while brocken := datei.read(1 << 20):
                    summe = zlib.crc32(brocken, summe)
            bekannt[(pfad.stat().st_size, summe)] = \
                pfad.relative_to(archiv).as_posix()
        except OSError:
            continue
    return bekannt


def _groesse(pfad: Path) -> int:
    try:
        return pfad.stat().st_size
    except OSError:
        return -1


def quellenname(angabe: str | Path) -> str:
    """Wie eine Quelle in der Datenbank heißt.

    Bei einem Ordner sein Name, bei einer Cloud der Zugang samt Pfad –
    ``meinewolke:Fotos``. **Das muss unterscheidbar bleiben**: Wer aus
    zwei Clouds erntet, soll später noch sehen können, woher ein Bild
    kam. Nach dem Aufräumen ist die Cloud leer, und dann ist dieser
    Eintrag das Einzige, was davon übrig ist.
    """
    if not isinstance(angabe, (str, Path)):
        # Eine fertig gebaute Quelle – etwa ein Handy. Sie bringt
        # ihren Namen selbst mit; `Path(objekt)` wäre ein TypeError.
        return getattr(angabe, "art", None) or angabe.__class__.__name__
    return str(angabe) if ist_wolke(str(angabe)) else Path(angabe).name


def _zeit_aus_dem_bild(quelle, pfad: str):
    """Den Aufnahmezeitpunkt aus dem EXIF der Datei selbst.

    Gibt ``None`` zurück, sobald irgendetwas nicht geht – eine Quelle,
    die sich nicht lesen lässt, darf den Lauf nicht stoppen, und ein
    Bild ohne EXIF ist der Normalfall bei Bildschirmfotos und Videos.
    """
    from .lokal import exif_datum

    name = pfad.rsplit("/", 1)[-1].lower()
    # Nur wo überhaupt EXIF stehen kann. Ein Video durchzulesen, um
    # dann nichts zu finden, kostet bei 8 MB je Datei spürbar Zeit.
    if not name.endswith((".jpg", ".jpeg", ".tif", ".tiff", ".heic",
                          ".heif", ".png", ".webp")):
        return None
    try:
        return exif_datum(quelle.lesen(pfad))
    except (OSError, KeyError, ValueError):
        return None


def erfassen(archiv: Path, quellen: list[str | Path], dienst=None, *,
             melden: Callable[[str, int, int], None] | None = None) -> int:
    """Orte, Titel, Alben und Fundorte in die Datenbank schreiben.

    ``dienst`` ist ein laufender rclone-Dienst. Fehlt er und ist eine
    Cloud unter den Quellen, wird einer gestartet – wie in
    :func:`wolkenernte.ernten.ernten`. Wer nur aus Ordnern erfasst,
    soll rclone nicht installiert haben müssen.

    ``melden`` bekommt Abschnitt, Nummer und Gesamtzahl.
    **Ohne diesen Weg sieht der Aufruf aus wie ein Absturz:** Das
    Durchsehen des Archivs liest jede Datei, um ihre Prüfsumme zu
    rechnen – bei 31 GB sind das Minuten. Im Fenster stand der Balken
    dabei auf 100 %, die Meldungen gingen in einen Papierkorb, und der
    Anwender sah ein eingefrorenes Fenster. Auf der Kommandozeile fiel
    es nie auf, weil dort die Zeilen durchlaufen.
    """
    eigener_dienst = None
    if dienst is None and any(ist_wolke(str(q)) for q in quellen):
        from .rclone import Dienst, RcloneFehler
        from .zugang import konfiguration, kennwort_vom_terminal
        try:
            dienst = eigener_dienst = Dienst.starten(
                konfiguration(), kennwort_holen=kennwort_vom_terminal)
        except RcloneFehler as fehler:
            print(fehler)
            return 1
    try:
        return _erfassen(archiv, quellen, dienst, melden)
    finally:
        if eigener_dienst is not None:
            eigener_dienst.beenden()


def _erfassen(archiv: Path, quellen: list[str | Path], dienst,
              melden=None) -> int:
    t0 = time.time()

    def sagen(abschnitt: str, nummer: int, gesamt: int) -> None:
        if melden:
            melden(abschnitt, nummer, gesamt)

    # Zuerst das Archiv: Dort steht, wo ein Bild heute liegt.
    print(f"=== Archiv: {archiv} ===")
    sagen("Archiv wird durchgesehen", 0, 0)
    bekannt = archiv_lesen(
        archiv,
        lambda n, g: (
            (print(f"  {n}/{g}", end="\r", flush=True)
             if n % 2000 == 0 else None),
            sagen("Archiv wird durchgesehen", n, g) if n % 50 == 0 or n == g
            else None)[0])
    print(f"  {len(bekannt)} Bilder im Archiv                    ")
    if not quellen:
        # **Ohne Quelle ist das kein Leerlauf.** Die Schleife gleich
        # darunter legt für jede Datei im Archiv eine Zeile an. Genau
        # das braucht, wer Bilder von Hand hineingelegt hat: Ohne Zeile
        # bekommen sie kein Schlagwort und keinen Titel - die Oberfläche
        # zeigt sie zwar, weil das Dateisystem die Wahrheit ist, aber
        # die Datenbank kennt sie nicht.
        print("  Keine Quelle angegeben – es wird nur das Archiv selbst")
        print("  eingelesen: Größe, Prüfsumme und Pfad. Orte, Titel und")
        print("  Alben stehen in den Quellen und kommen dabei nicht dazu,")
        print("  und Aufnahmedaten auch nicht.")
        # **Dieser Hinweis kostete eine halbe Stunde Laufzeit.** Am
        # 03.12.2026 wurde genau dieser Aufruf zum Reparieren fehlender
        # Aufnahmedaten benutzt - und reparierte nichts, weil er das
        # gar nicht tut. Der Satz oben stand schon da; er sagte nur
        # nicht, was man stattdessen nehmen soll.
        print("  Für fehlende Aufnahmedaten: wolkenernte datum <Archiv>")

    with Bestand(archiv) as bestand:
        for (groesse, summe), pfad in bekannt.items():
            bestand.bild_merken(groesse, summe, pfad=pfad)
        bestand.sichern()

        for angabe in quellen:
            name_der_quelle = quellenname(angabe)
            print(f"\n=== Quelle: {name_der_quelle} ===")
            quelle, art = quelle_oeffnen(angabe, dienst)
            print(f"  {art}")
            if hasattr(quelle, "pruefsummen_rechnen"):
                print("  Prüfsummen werden gerechnet")
                sagen("Prüfsummen der Quelle", 0, 0)
                quelle.pruefsummen_rechnen(
                    zusatzgroessen={g for g, _ in bekannt},
                    fortschritt=lambda n, g: (
                        (print(f"  {n}/{g}", end="\r", flush=True)
                         if n % 2000 == 0 else None),
                        sagen("Prüfsummen der Quelle", n, g)
                        if n % 10 == 0 or n == g else None)[0],
                )

            medien, jsons = [], set()
            for e in quelle:
                name = e.pfad.rsplit("/", 1)[-1]
                if name.lower().endswith(".json"):
                    jsons.add(e.pfad)
                elif _ist_medium(name):
                    medien.append(e.pfad)

            mit_ort = mit_alben = 0
            for z in zuordnen(medien, jsons):
                eintrag = quelle.eintrag(z.medium)
                if eintrag is None or not eintrag.pruefsumme:
                    continue
                kennung = (eintrag.groesse, eintrag.pruefsumme)

                angaben = None
                if z.metadaten:
                    try:
                        angaben = aus_json(quelle.lesen(z.metadaten),
                                           sicher=z.sicher)
                    except (MetadatenFehler, OSError):
                        angaben = None

                # **Ohne JSON das Bild selbst fragen.**
                # Am 02.12.2026 am eigenen Bestand erlebt: Eine
                # selbst gepackte ZIP ohne Takeout-Struktur brachte 338
                # Bilder ins Archiv - richtig einsortiert nach
                # 2026-09, 2026-10, 2026-11, denn `ernten` liest das
                # EXIF -, aber **ohne Datum in der Datenbank**, denn
                # `erfassen` las nur die JSONs. Die Dateien standen
                # danach im richtigen Ordner und fehlten zugleich in
                # jedem Zeitfilter.
                #
                # Nur das EXIF, nicht die Dateizeit: Die kann von einem
                # Kopiervorgang stammen und wäre dann eine Erfindung.
                # Ein vorhandenes Datum wird dabei nicht angetastet -
                # `bild_merken` setzt per COALESCE nur, was leer ist.
                if angaben is None or angaben.aufgenommen is None:
                    aus_bild = _zeit_aus_dem_bild(quelle, z.medium)
                    if aus_bild is not None:
                        angaben = (replace(angaben, aufgenommen=aus_bild)
                                   if angaben is not None
                                   else Angaben(aufgenommen=aus_bild))

                bild_id = bestand.bild_merken(
                    *kennung,
                    pfad=bekannt.get(kennung),
                    aufgenommen=angaben.aufgenommen if angaben else None,
                    ort=angaben.ort if angaben else None,
                    titel=angaben.titel if angaben else "",
                    beschreibung=angaben.beschreibung if angaben else "",
                    favorit=bool(angaben and angaben.favorit),
                    papierkorb=bool(angaben and angaben.papierkorb),
                    archiviert=bool(angaben and angaben.archiviert),
                )
                if angaben and angaben.ort:
                    mit_ort += 1

                bestand.fundort_merken(bild_id, name_der_quelle, z.medium)
                name = albumname(z.medium)
                if name:
                    bestand.album_zuordnen(bild_id, name)
                    mit_alben += 1

            bestand.sichern()
            print(f"  {len(medien)} Bilder erfasst, {mit_ort} mit Ort, "
                  f"{mit_alben} Albumzuordnungen        ")
            if hasattr(quelle, "schliessen"):
                quelle.schliessen()

        print(f"\n=== Ergebnis nach {(time.time()-t0)/60:.1f} Minuten ===")
        print(f"  {bestand.zahlen()}")
        print("\n  Die größten Alben:")
        for name, anzahl in bestand.alben()[:12]:
            print(f"    {anzahl:>5}  {name}")
    return 0
