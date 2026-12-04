"""Zwei Fassungen derselben Aufnahme – welche ist die bessere?

**»Nimm die größere Datei« ist falsch, und zwar nachweislich.** Am
03.12.2026 sind 550 Aufnahmen eines Handys gegen das Archiv gehalten
worden. 533 waren bytegleich schon da, 14 wichen ab – und diese 14
zerfielen in drei Gruppen, die man unterschiedlich behandeln muss:

*Sechs hatten ein anderes Seitenverhältnis.* ``IMG_20260109_110958675``
liegt auf dem Handy als 1854×2781 vor, im Archiv als 4096×3072. Das ist
keine schlechtere Auflösung, das ist ein **anderer Bildausschnitt** –
ein Zuschnitt, den jemand absichtlich gemacht hat. Wer hier »die
bessere« behält, wirft eine Bearbeitung weg.

*Vier waren auf dem Handy besser, auf verräterische Weise:* gleiche
Pixelzahl, mehr Daten. 4096×3072 auf beiden Seiten, 1,27 MB gegen
0,93 MB. Das ist Googles »Speicherplatz sparen« – dieselbe Aufnahme,
nachträglich zusammengedrückt. Das Handy hat das Original.

*Vier waren im Archiv besser*, teils mehr Pixel, teils mehr Daten bei
gleichen Pixeln.

Daraus folgt die Regel, die dieses Modul anwendet – und sie entscheidet
im Zweifel **gar nichts**.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

#: Wie stark sich das Seitenverhältnis unterscheiden darf, bevor zwei
#: Bilder als verschiedene Ausschnitte gelten.
#:
#: **Nicht null.** Ein Zuschnitt um wenige Pixel – etwa weil eine
#: Bearbeitung auf gerade Maße rundet – ist noch dasselbe Bild. Ein
#: Seitenverhältnis von 1,333 gegen 1,500 ist es nicht. Der Wert liegt
#: dazwischen und ist am gemessenen Bestand geprüft: Die sechs echten
#: Zuschnitte lagen alle weit darüber, die acht Kompressionsfälle alle
#: bei exakt 0.
SPIELRAUM = 0.01


#: Wie viel größer die bessere Datei mindestens sein muss, wenn die
#: Pixelzahl gleich ist.
#:
#: **Ohne diese Grenze entscheidet Rauschen.** Im Probelauf am
#: 03.12.2026 standen Paare wie »4618×3464 2,93 MB gegen 4618×3464
#: 2,93 MB« zur Wegräumung an – ein paar Byte Unterschied, erzeugt von
#: einem anderen JPEG-Kodierer oder einem Metadatenfeld. Die echten
#: Fälle liegen weit darüber: Googles Sparfassungen waren 37 % und
#: 143 % kleiner als das Original.
MINDESTVORSPRUNG = 0.10

#: Wie viel mehr Pixel es sein müssen, damit es »mehr Pixel« heißt.
#:
#: **Ein Pixel ist keine Auflösung.** Am 04.12.2026 stand 607×1080
#: gegen 607×1079 zur Wegräumung an – eine Bildzeile Unterschied,
#: begründet mit »mehr Pixel«. Der Mindestvorsprung oben greift nur bei
#: *gleicher* Pixelzahl; ein einziges Pixel umging ihn vollständig.
#:
#: Die Grenze ist eng gesetzt, weil die Messung es hergibt: Von 1.163
#: Vorschlägen lag genau **einer** unter 1 %. Die nächsten – 3,8 %,
#: 4,4 %, 5,2 % – hatten alle nebenbei das Zehnfache an Daten und sind
#: zweifelsfrei. Unterhalb der Grenze wird nicht etwa gar nicht
#: entschieden, sondern über die Dateigröße, und dort gilt wieder
#: ``MINDESTVORSPRUNG``.
PIXELSPIELRAUM = 0.01

#: Namensteile, die eine **absichtliche Bearbeitung** verraten.
#:
#: Google hängt sie an, wenn jemand ein Bild in Google Fotos bearbeitet
#: hat. Für den Fingerabdruck sieht die Bearbeitung aus wie dasselbe
#: Bild – sie ist aber eine eigene Entscheidung, genau wie ein
#: Zuschnitt. Am Testbestand hätte das Wegräumen sonst Filterfassungen
#: zugunsten der Originale verworfen.
BEARBEITUNGSSPUREN = ("-bearbeitet", "-edited", "-effects", "-edit")


def ist_bearbeitet(pfad: str) -> bool:
    """Ob der Name eine absichtliche Bearbeitung verrät."""
    name = Path(pfad).name.lower()
    return any(spur in name for spur in BEARBEITUNGSSPUREN)


class Urteil(Enum):
    """Was über zwei Fassungen zu sagen ist."""

    GLEICH = "bytegleich"
    LINKS = "die erste ist besser"
    RECHTS = "die zweite ist besser"
    VERSCHIEDEN = "anderer Bildausschnitt – beide behalten"
    UNKLAR = "nicht zu entscheiden"


@dataclass(frozen=True)
class Fassung:
    """Was über eine Datei bekannt sein muss, um sie zu vergleichen."""

    pfad: str
    bytes: int
    breite: int = 0
    hoehe: int = 0

    @property
    def pixel(self) -> int:
        return self.breite * self.hoehe

    @property
    def seitenverhaeltnis(self) -> float:
        """Immer ≥ 1 – die Aufnahmerichtung spielt keine Rolle.

        **Hochkant und quer sind dieselbe Aufnahme.** Am Testgerät lag
        dasselbe Bild einmal als 2304×4096 und einmal als 4096×2304
        vor: identische Pixelzahl, nur anders herum abgelegt, weil die
        eine Fassung die EXIF-Aufnahmerichtung schon eingerechnet hat.
        Ohne diese Normierung gälten sie als verschiedene Bilder.
        """
        kurz, lang = sorted((self.breite, self.hoehe))
        return lang / kurz if kurz else 0.0


def masse_lesen(rohdaten: bytes) -> tuple[int, int]:
    """Breite und Höhe aus den Bilddaten. ``(0, 0)``, wenn es nicht geht."""
    try:
        from PIL import Image
    except ImportError:
        return (0, 0)
    try:
        with Image.open(io.BytesIO(rohdaten)) as bild:
            return bild.size
    except Exception:
        # Videos, beschädigte Dateien, unbekannte Formate. Für uns
        # alle gleichbedeutend mit »keine Maße«.
        return (0, 0)


def fassung_von(datei: Path, *, rohdaten: bytes | None = None) -> Fassung:
    """Eine Datei als :class:`Fassung`, Maße inklusive."""
    daten = rohdaten if rohdaten is not None else datei.read_bytes()
    breite, hoehe = masse_lesen(daten)
    return Fassung(str(datei), len(daten), breite, hoehe)


def vergleichen(links: Fassung, rechts: Fassung) -> Urteil:
    """Welche der beiden Fassungen die bessere ist.

    **Im Zweifel keine.** Lieber zwei Dateien im Archiv als eine
    verlorene Bearbeitung; das Programm verspricht an jeder anderen
    Stelle dasselbe.
    """
    if links.bytes == rechts.bytes and links.pixel == rechts.pixel:
        return Urteil.GLEICH

    # Ohne Maße – Videos, kaputte Dateien – wird nicht geurteilt. Die
    # Dateigröße allein sagt bei einem Video gar nichts: ein anderer
    # Schnitt ist kürzer und deshalb kleiner.
    if not links.pixel or not rechts.pixel:
        return Urteil.UNKLAR

    if abs(links.seitenverhaeltnis - rechts.seitenverhaeltnis) > SPIELRAUM:
        return Urteil.VERSCHIEDEN

    mehr, weniger = sorted((links.pixel, rechts.pixel))[::-1]
    if weniger and (mehr - weniger) / weniger > PIXELSPIELRAUM:
        return Urteil.LINKS if links.pixel > rechts.pixel else Urteil.RECHTS

    # Gleiche Pixelzahl, verschiedene Dateigröße: Eine der beiden wurde
    # nachträglich zusammengedrückt. Die größere ist das Original –
    # **aber nur bei deutlichem Vorsprung**, sonst entscheidet Rauschen.
    groesser, kleiner = sorted((links.bytes, rechts.bytes))[::-1]
    if not kleiner or (groesser - kleiner) / kleiner < MINDESTVORSPRUNG:
        return Urteil.GLEICH if groesser == kleiner else Urteil.UNKLAR
    return Urteil.LINKS if links.bytes > rechts.bytes else Urteil.RECHTS


def in_worten(urteil: Urteil, links: Fassung, rechts: Fassung) -> str:
    """Eine Zeile, die den Grund nennt – nicht nur das Ergebnis."""
    masse = (f"{links.breite}×{links.hoehe} {links.bytes/1e6:.2f} MB  gegen  "
             f"{rechts.breite}×{rechts.hoehe} {rechts.bytes/1e6:.2f} MB")
    if urteil is Urteil.VERSCHIEDEN:
        return f"{masse} – anderer Bildausschnitt, beide behalten"
    if urteil is Urteil.GLEICH:
        return f"{masse} – dieselbe Datei"
    if urteil is Urteil.UNKLAR:
        grund = ("ohne Maße nicht zu entscheiden"
                 if not links.pixel or not rechts.pixel
                 else "der Größenunterschied ist zu gering, um etwas zu "
                      "bedeuten")
        return f"{masse} – {grund}"
    besser, schlechter = ((links, rechts) if urteil is Urteil.LINKS
                          else (rechts, links))
    # **Der Grund muss zur Regel passen.** Bei einem Pixelunterschied
    # unterhalb des Spielraums hat nicht die Pixelzahl entschieden,
    # sondern die Dateigröße – dann »mehr Pixel« zu schreiben wäre
    # eine falsche Begründung für eine richtige Entscheidung.
    mehr, weniger = sorted((besser.pixel, schlechter.pixel))[::-1]
    ueber_spielraum = weniger and (mehr - weniger) / weniger > PIXELSPIELRAUM
    grund = ("mehr Pixel"
             if besser.pixel > schlechter.pixel and ueber_spielraum
             else "praktisch gleiche Pixel, mehr Daten – die andere "
                  "wurde nachträglich zusammengedrückt")
    return f"{masse} – {urteil.value} ({grund})"
