"""Zugänge ansehen, neu anmelden, entfernen.

**Das Entfernen fehlte ganz.** Bis zum 02.12.2026 gab es keinen Weg,
einen Zugang wieder loszuwerden – weder im Fenster noch im Terminal;
``config/delete`` wurde nur intern benutzt, um einen halb angelegten
Zugang wegzuräumen. Wer sich einmal vertippt oder einen Dienst nicht
mehr nutzt, schleppte ihn mit.

**Ein eigener Dialog, kein Knopf in den Untermenüs.** Die Untermenüs
»Bilder holen aus« und »In der Cloud aufräumen« füllen sich beim
Aufklappen und dürfen dabei nichts Modales öffnen – siehe den Absturz,
der in ``hauptfenster._zugaenge_auffrischen`` beschrieben ist.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..anbieter import NACH_KENNUNG, darf_loeschen
from ..farben import GRAU_MITTE


class Zugangsliste(QDialog):
    """Die eingerichteten Zugänge, mit Knöpfen daneben."""

    def __init__(self, dienst, eltern=None) -> None:
        super().__init__(eltern)
        self.dienst = dienst
        self.setWindowTitle("Zugänge verwalten – WOLKENErnte")
        self.resize(620, 400)

        self.baum = QTreeWidget()
        self.baum.setHeaderLabels(["Zugang", "Anbieter", "Löschen erlaubt"])
        self.baum.setColumnWidth(0, 220)
        self.baum.setRootIsDecorated(False)
        self.baum.currentItemChanged.connect(self._auswahl_geaendert)

        hinweis = QLabel(
            "»Entfernen« löscht nur die Anmeldedaten auf diesem Rechner. "
            "In der Wolke wird dabei nichts gelöscht, und bereits "
            "geerntete Bilder bleiben im Archiv.")
        hinweis.setWordWrap(True)
        hinweis.setStyleSheet(
            f"padding: .5em; border-left: 3px solid {GRAU_MITTE};")

        self.anmelden_knopf = QPushButton("Neu anmelden …")
        self.anmelden_knopf.setToolTip(
            "Holt ein frisches Zugangstoken. Nötig, wenn »empty token "
            "found« gemeldet wird – bei Google und Microsoft läuft die "
            "Anmeldung von Zeit zu Zeit ab.")
        self.anmelden_knopf.clicked.connect(self._neu_anmelden)

        self.entfernen_knopf = QPushButton("Entfernen …")
        self.entfernen_knopf.clicked.connect(self._entfernen)

        reihe = QHBoxLayout()
        reihe.addWidget(self.anmelden_knopf)
        reihe.addWidget(self.entfernen_knopf)
        reihe.addStretch(1)

        knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        knoepfe.button(
            QDialogButtonBox.StandardButton.Close).setText("Schließen")
        knoepfe.rejected.connect(self.reject)

        aufbau = QVBoxLayout(self)
        aufbau.addWidget(self.baum, 1)
        aufbau.addLayout(reihe)
        aufbau.addWidget(hinweis)
        aufbau.addWidget(knoepfe)

        self._auffrischen()

    # -- Liste -------------------------------------------------------------

    def _auffrischen(self) -> None:
        self.baum.clear()
        for name in self.dienst.remotes():
            art = self.dienst.art(name)
            anbieter = NACH_KENNUNG.get(art)
            zeile = QTreeWidgetItem(self.baum, [
                name,
                anbieter.name if anbieter else f"{art or 'unbekannt'}",
                "ja" if darf_loeschen(art) else "nein – dort nur lesbar",
            ])
            zeile.setData(0, Qt.ItemDataRole.UserRole, name)
        if self.baum.topLevelItemCount():
            self.baum.setCurrentItem(self.baum.topLevelItem(0))
        self._auswahl_geaendert(self.baum.currentItem())

    def _auswahl_geaendert(self, jetzt, _vorher=None) -> None:
        an = jetzt is not None
        self.anmelden_knopf.setEnabled(an)
        self.entfernen_knopf.setEnabled(an)

    def _gewaehlt(self) -> str | None:
        zeile = self.baum.currentItem()
        if zeile is None:
            return None
        return zeile.data(0, Qt.ItemDataRole.UserRole)

    # -- Handlungen --------------------------------------------------------

    def _neu_anmelden(self) -> None:
        """Auf das Terminal verweisen, statt es halb nachzubauen.

        **Der Browserteil gehört nicht ins Fenster.** Die Anmeldung ist
        ein Gespräch mit wechselnden Rückfragen, deren Zahl und Art vom
        Anbieter abhängt; im Terminal steht es fertig und auf Deutsch.
        Ein zweiter, halb gepflegter Nachbau wäre die Stelle, an der
        beide auseinanderlaufen.
        """
        name = self._gewaehlt()
        if name is None:
            return
        QMessageBox.information(
            self, "WOLKENErnte",
            f"Die Anmeldung läuft über den Browser und fragt dabei "
            f"mehrmals nach. Dieser Befehl führt Sie auf Deutsch "
            f"hindurch:\n\n"
            f"    wolkenernte zugang anmelden {name}\n\n"
            f"Danach WOLKENErnte einmal neu starten – der laufende "
            f"rclone-Dienst kennt das alte Token noch.")

    def _entfernen(self) -> None:
        """Nach Rückfrage mit Abtippen des Namens.

        **Ein »Ja« ist zu schnell geklickt.** Im Zweifel steht der
        falsche Zugang auf dem Spiel, und ein versehentlich entfernter
        OAuth-Zugang bedeutet den ganzen Browserweg noch einmal.
        """
        from ..rclone import RcloneFehler

        name = self._gewaehlt()
        if name is None:
            return

        getippt, gedrueckt = QInputDialog.getText(
            self, "Zugang entfernen",
            f"Den Zugang »{name}« entfernen?\n\n"
            f"In der Wolke wird nichts gelöscht, und geerntete Bilder "
            f"bleiben im Archiv.\n\n"
            f"Zum Bestätigen »{name}« eintippen:",
            QLineEdit.EchoMode.Normal)
        if not gedrueckt or getippt.strip() != name:
            return

        try:
            self.dienst.rufen("config/delete", {"name": name})
        except RcloneFehler as fehler:
            QMessageBox.warning(self, "WOLKENErnte", str(fehler))
            return
        self._auffrischen()
