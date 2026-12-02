"""Was ein Erntelauf zurückgibt.

**Ein Rückgabewert ist keine Zahl.** ``ernten`` liefert ``0`` für
»gelaufen«, so wie es die Kommandozeile braucht. Das Fenster zeigte
genau diesen Wert unter »Geholt:« – und damit nie eine echte Zahl.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path



class DieZahlImFensterWarImmerNull(unittest.TestCase):
    """»Geholt: 0« stand auch nach 338 geholten Bildern da.

    ``ernten`` liefert einen Rückgabewert für die Kommandozeile – ``0``
    heißt »gelaufen«. Das Fenster zeigte genau diesen Wert unter
    »Geholt:« an und hat damit **nie** eine echte Zahl gezeigt.
    Aufgefallen am 02.12.2026, als ein Lauf 338 Bilder ins Archiv
    brachte und trotzdem »0« meldete.
    """

    def setUp(self) -> None:
        self.ordner = Path(tempfile.mkdtemp(prefix="we-zahl-"))
        self.quelle = self.ordner / "quelle"
        self.quelle.mkdir()
        for nummer in range(3):
            # Verschiedener Inhalt, sonst gelten sie als Doppelgänger.
            (self.quelle / f"bild{nummer}.jpg").write_bytes(
                b"\xff\xd8\xff" + bytes([nummer]) * (100 + nummer))
        self.archiv = self.ordner / "archiv"
        self.archiv.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.ordner, ignore_errors=True)

    def test_ernten_gibt_weiter_einen_rueckgabewert(self) -> None:
        """Die Kommandozeile hängt daran – das darf sich nicht ändern."""
        from wolkenernte.ernten import ernten

        self.assertEqual(ernten(self.archiv, [self.quelle]), 0)

    def test_mit_bilanz_gibt_die_echte_zahl(self) -> None:
        from wolkenernte.ernten import ernten_mit_bilanz

        ergebnis = ernten_mit_bilanz(self.archiv, [self.quelle])
        self.assertEqual(ergebnis.uebernommen, 3)
        self.assertGreater(ergebnis.bytes_geschrieben, 0)

    def test_ein_zweiter_lauf_holt_nichts_mehr(self) -> None:
        """Und sagt das auch – statt wieder nur »0« zu zeigen."""
        from wolkenernte.ernten import ernten_mit_bilanz

        ernten_mit_bilanz(self.archiv, [self.quelle])
        zweiter = ernten_mit_bilanz(self.archiv, [self.quelle])
        self.assertEqual(zweiter.uebernommen, 0)
        self.assertIn("0 Bilder übernommen", str(zweiter))
