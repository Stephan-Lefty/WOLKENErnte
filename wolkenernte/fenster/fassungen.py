"""Die Entscheidungen durchblättern, bevor etwas weggeräumt wird.

**Eine JSONL-Datei ist keine Grundlage für 1.159 Entscheidungen.** Nach
dem ersten scharfen Aufräumlauf am 03.12.2026 gab es nur ein Protokoll
zum Nachlesen – Pfade und Begründungen als Text. Wer so prüfen soll, ob
das Programm das richtige Bild weggeräumt hat, prüft nicht, sondern
vertraut.

Hier liegen beide Fassungen **nebeneinander**, in voller Größe, mit
Maßen und Begründung. Eine Pfeiltaste weiter, eine zurück.

**Und die Reihenfolge ist nicht beliebig.** Vorn stehen die knappsten
Fälle – die, bei denen sich die beiden Fassungen am wenigsten
unterscheiden und die Entscheidung am ehesten falsch sein könnte. Wer
nach zwanzig Bildern aufhört, hat dann die zwanzig heikelsten gesehen
und nicht zwanzig beliebige.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..bereinigen import (
    AUSGENOMMEN,
    ausnahmen_lesen,
    ausnahmen_schreiben,
)
from ..farben import BLAU, GRAU_KOHLE, GRAU_MITTE, ROT_HELL, WEISS


def _laden(pfad: Path, kante: int) -> QPixmap:
    """Ein Bild laden – **mit** der EXIF-Aufnahmerichtung.

    ``QPixmap.load()`` beachtet sie nicht und legt hochkant gehaltene
    Bilder auf die Seite; ``QImageReader`` kann es, aber nur auf
    ausdrückliche Ansage. Dieselbe Falle wie in ``ansicht.py``.
    """
    leser = QImageReader(str(pfad))
    leser.setAutoTransform(True)
    bild = leser.read()
    if bild.isNull():
        return QPixmap()
    return QPixmap.fromImage(bild).scaled(
        kante, kante, Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation)


class Seite(QFrame):
    """Eine der beiden Fassungen, mit Aufschrift darunter."""

    def __init__(self, titel: str, farbe: str) -> None:
        super().__init__()
        self.setStyleSheet(
            f"QFrame {{ border: 2px solid {farbe}; border-radius: 6px; }}")

        self.kopf = QLabel(titel)
        self.kopf.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kopf.setStyleSheet(
            f"border: 0; background: {farbe}; color: {WEISS}; "
            f"padding: 4px; font-weight: bold;")

        self.bild = QLabel()
        self.bild.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bild.setMinimumSize(420, 420)
        self.bild.setStyleSheet("border: 0;")

        self.fuss = QLabel()
        self.fuss.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fuss.setWordWrap(True)
        self.fuss.setStyleSheet(f"border: 0; color: {GRAU_MITTE}; padding: 4px;")

        aufbau = QVBoxLayout(self)
        aufbau.setContentsMargins(0, 0, 0, 0)
        aufbau.addWidget(self.kopf)
        aufbau.addWidget(self.bild, 1)
        aufbau.addWidget(self.fuss)

    def zeigen(self, archiv: Path, pfad: str) -> None:
        # **Auch im Papierkorb nachsehen.** Nach einem scharfen Lauf
        # liegt die abgelegte Fassung nicht mehr an ihrem Platz – man
        # soll die Entscheidung aber gerade *dann* noch ansehen können,
        # solange `--zurueck` sie noch zurückholen kann.
        from ..bereinigen import ABGELEGT

        datei = archiv / pfad
        if not datei.is_file():
            datei = archiv / ABGELEGT / pfad
        if not datei.is_file():
            self.bild.setText("Datei nicht gefunden")
            self.fuss.setText(pfad)
            return
        bild = _laden(datei, 420)
        if bild.isNull():
            self.bild.setText("lässt sich nicht anzeigen")
        else:
            self.bild.setPixmap(bild)
        masse = ""
        leser = QImageReader(str(datei))
        groesse = leser.size()
        if groesse.isValid():
            masse = f"{groesse.width()}×{groesse.height()}  ·  "
        self.fuss.setText(
            f"{masse}{datei.stat().st_size / 1e6:.2f} MB\n{pfad}")


class Durchblaettern(QDialog):
    """Beide Fassungen nebeneinander, eine nach der anderen.

    **Wer widerspricht, widerspricht dauerhaft.** Ein »Doch behalten«
    schreibt den Pfad in ``.wolkenernte/nicht-wegraeumen.txt``; der
    Plan überspringt ihn künftig. Eine Durchsicht, deren Ergebnis beim
    nächsten Lauf wieder weg ist, wäre vergebliche Mühe.
    """

    def __init__(self, archiv: Path, vorschlaege: list, eltern=None) -> None:
        super().__init__(eltern)
        self.archiv = archiv
        self.vorschlaege = vorschlaege
        self.stelle = 0
        self.ausnahmen = ausnahmen_lesen(archiv)
        self.zurueckgeholt = 0

        self.setWindowTitle("Fassungen durchsehen – WOLKENErnte")
        self.resize(1000, 640)

        self.links = Seite("behalten", BLAU)
        self.rechts = Seite("wird abgelegt", ROT_HELL)

        nebeneinander = QHBoxLayout()
        nebeneinander.addWidget(self.links, 1)
        nebeneinander.addWidget(self.rechts, 1)

        self.grund = QLabel()
        self.grund.setWordWrap(True)
        self.grund.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.grund.setStyleSheet(
            f"background: {GRAU_KOHLE}; padding: .6em; border-radius: 4px;")

        self.stand = QLabel()
        self.stand.setStyleSheet(f"color: {GRAU_MITTE};")

        self.meldung = QLabel()
        self.meldung.setStyleSheet(f"color: {BLAU};")

        self.zurueck_knopf = QPushButton("← Zurück")
        self.zurueck_knopf.clicked.connect(lambda: self._springen(-1))
        self.weiter_knopf = QPushButton("Weiter →")
        self.weiter_knopf.clicked.connect(lambda: self._springen(+1))

        self.behalten_knopf = QPushButton("Doch behalten")
        self.behalten_knopf.setToolTip(
            "Holt die Fassung aus dem Papierkorb zurück und nimmt sie "
            "von künftigen Läufen aus.")
        self.behalten_knopf.clicked.connect(self._doch_behalten)

        reihe = QHBoxLayout()
        reihe.addWidget(self.stand)
        reihe.addWidget(self.meldung)
        reihe.addStretch(1)
        reihe.addWidget(self.behalten_knopf)
        reihe.addWidget(self.zurueck_knopf)
        reihe.addWidget(self.weiter_knopf)

        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        knoepfe.button(
            QDialogButtonBox.StandardButton.Close).setText("Schließen")
        knoepfe.rejected.connect(self.accept)

        aufbau = QVBoxLayout(self)
        aufbau.addLayout(nebeneinander, 1)
        aufbau.addWidget(self.grund)
        aufbau.addLayout(reihe)
        aufbau.addWidget(knoepfe)

        # **Die Pfeiltasten sind der eigentliche Weg.** Wer tausend
        # Paare durchsieht, klickt nicht tausendmal auf einen Knopf.
        QShortcut(QKeySequence(Qt.Key.Key_Right), self,
                  lambda: self._springen(+1))
        QShortcut(QKeySequence(Qt.Key.Key_Left), self,
                  lambda: self._springen(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self._doch_behalten)

        self._auffrischen()

    def _springen(self, schritte: int) -> None:
        neu = self.stelle + schritte
        if 0 <= neu < len(self.vorschlaege):
            self.stelle = neu
            self._auffrischen()

    def _doch_behalten(self) -> None:
        """Ausnehmen – und die Datei zurückholen, wenn sie schon weg ist.

        **Beides gehört zusammen.** Ein erster Entwurf schrieb nur die
        Ausnahme; die Datei blieb im Papierkorb liegen und wäre erst
        beim nächsten Lauf nicht wieder abgelegt worden. Wer beim
        Durchsehen widerspricht, meint aber *dieses* Bild, nicht erst
        das nächste Mal.
        """
        from ..bereinigen import ABGELEGT, zurueck

        if not self.vorschlaege:
            return
        pfad = self.vorschlaege[self.stelle].ablegen
        self.ausnahmen.add(pfad)
        ausnahmen_schreiben(self.archiv, self.ausnahmen)

        if (self.archiv / ABGELEGT / pfad).is_file():
            zahl, fehler = zurueck(self.archiv, {pfad})
            self.zurueckgeholt += zahl
            if fehler:
                self.meldung.setText(fehler[0])
            else:
                self.meldung.setText(
                    "zurückgeholt und künftig ausgenommen")
        else:
            self.meldung.setText("künftig ausgenommen")

        self._auffrischen()
        self._springen(+1)

    def _auffrischen(self) -> None:
        if not self.vorschlaege:
            self.grund.setText("Nichts zum Durchsehen.")
            return
        vorschlag = self.vorschlaege[self.stelle]
        self.links.zeigen(self.archiv, vorschlag.behalten)
        self.rechts.zeigen(self.archiv, vorschlag.ablegen)

        ausgenommen = vorschlag.ablegen in self.ausnahmen
        self.grund.setText(
            f"<b>Diese Fassung bleibt im Archiv.</b><br>{vorschlag.grund}"
            if ausgenommen else vorschlag.grund)
        self.rechts.kopf.setText(
            "bleibt – von Hand ausgenommen" if ausgenommen
            else "wird abgelegt")
        self.rechts.kopf.setStyleSheet(
            f"border: 0; background: {BLAU if ausgenommen else ROT_HELL}; "
            f"color: {WEISS}; padding: 4px; font-weight: bold;")
        self.behalten_knopf.setEnabled(not ausgenommen)

        self.stand.setText(
            f"{self.stelle + 1} von {len(self.vorschlaege)}"
            f"   ·   {len(self.ausnahmen)} ausgenommen"
            f"   ·   {self.zurueckgeholt} zurückgeholt"
            f"   ·   die knappsten zuerst")
        self.zurueck_knopf.setEnabled(self.stelle > 0)
        self.weiter_knopf.setEnabled(self.stelle < len(self.vorschlaege) - 1)


def durchsehen(archiv: Path, vorschlaege: list,
               eltern=None) -> tuple[int, int]:
    """Die Ansicht öffnen; gibt Ausnahmen und Zurückgeholte zurück."""
    dialog = Durchblaettern(archiv, vorschlaege, eltern)
    dialog.exec()
    return len(dialog.ausnahmen), dialog.zurueckgeholt


__all__ = ["AUSGENOMMEN", "Durchblaettern", "Seite", "durchsehen"]
