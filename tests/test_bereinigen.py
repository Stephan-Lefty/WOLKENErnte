"""Schlechtere Fassungen wegräumen – der einzige Eingriff ins Archiv.

Überall sonst gilt: kopieren, nie verschieben, nichts löschen ohne
Nachweis. Hier wird eine Datei aus dem Bestand genommen, und deshalb
prüfen diese Tests vor allem, **was nicht passieren darf**.
"""

from __future__ import annotations

import io
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from wolkenernte.bereinigen import (
    ABGELEGT,
    PROTOKOLL,
    Vorschlag,
    ausfuehren,
    planen,
    zurueck,
)
from wolkenernte.bestand import Bestand

try:
    from PIL import Image
    HAT_PILLOW = True
except ImportError:
    HAT_PILLOW = False


def _foto(muster: int, breite: int = 320, hoehe: int = 240,
          guete: int = 90) -> bytes:
    """Wie ein Foto: weiche Verläufe, keine feinen Muster.

    Ein Schachbrett wäre maximal empfindlich für JPEG-Artefakte und
    ergäbe für dieselbe Aufnahme in zwei Güten verschiedene
    Fingerabdrücke – diese Falle ist in diesem Projekt schon
    zugeschnappt.
    """
    bild = Image.new("RGB", (breite, hoehe))
    pixel = bild.load()
    for x in range(breite):
        for y in range(hoehe):
            himmel = int(200 - 120 * y / hoehe)
            oben = y < hoehe * 0.45
            rot = himmel if oben else int(60 + 90 * (x / breite))
            gruen = (int(himmel * 0.9) if oben
                     else int(100 + 60 * (y / hoehe)))
            blau = 230 if oben else int(40 + 30 * muster)
            if muster and (x // (breite // 3)) == muster % 3 and y > hoehe * .5:
                rot, gruen, blau = 230, 220, 200
            pixel[x, y] = (min(rot, 255), min(gruen, 255), min(blau, 255))
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=guete)
    return puffer.getvalue()


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class EinArchivMitZweiFassungen(unittest.TestCase):
    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-bereinigen-"))
        self.gut = "2024/2024-05/IMG_20240508_081232.jpg"
        self.schlecht = "2024/2024-05/IMG_20240508_081232-2.jpg"

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def _anlegen(self, pfad: str, daten: bytes, nummer: int) -> int:
        datei = self.archiv / pfad
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(daten)
        with Bestand(self.archiv) as bestand:
            kennung = bestand.bild_merken(len(daten), nummer, pfad=pfad)
            bestand.sichern()
        return kennung

    def _paar(self) -> tuple[int, int]:
        gut = self._anlegen(self.gut, _foto(1, guete=95), 101)
        schlecht = self._anlegen(self.schlecht, _foto(1, guete=25), 102)
        with Bestand(self.archiv) as bestand:
            from wolkenernte.aehnlich import fingerabdruck

            for kennung, pfad in ((gut, self.gut), (schlecht, self.schlecht)):
                bestand.fingerabdruck_merken(
                    kennung, fingerabdruck(self.archiv / pfad))
            bestand.sichern()
        return gut, schlecht

    # -- Planen ------------------------------------------------------------

    def test_die_schlechtere_wird_vorgeschlagen(self) -> None:
        self._paar()
        vorschlaege, gruppen = planen(self.archiv)
        self.assertEqual(gruppen, 1)
        self.assertEqual(len(vorschlaege), 1)
        self.assertEqual(vorschlaege[0].ablegen, self.schlecht)
        self.assertEqual(vorschlaege[0].behalten, self.gut)

    def test_eine_bearbeitung_sperrt_die_gruppe(self) -> None:
        """»-bearbeitet« ist eine Entscheidung, keine schlechtere Fassung."""
        gut = self._anlegen("2024/a.jpg", _foto(1, guete=95), 201)
        schlecht = self._anlegen("2024/a-bearbeitet.jpg",
                                 _foto(1, guete=25), 202)
        with Bestand(self.archiv) as bestand:
            from wolkenernte.aehnlich import fingerabdruck

            for kennung, pfad in ((gut, "2024/a.jpg"),
                                  (schlecht, "2024/a-bearbeitet.jpg")):
                bestand.fingerabdruck_merken(
                    kennung, fingerabdruck(self.archiv / pfad))
            bestand.sichern()
        vorschlaege, gruppen = planen(self.archiv)
        self.assertEqual(gruppen, 1, "die Gruppe wurde nicht gefunden")
        self.assertEqual(vorschlaege, [],
                         "eine Bearbeitung wurde zum Wegräumen vorgeschlagen")

    # -- Ausführen ---------------------------------------------------------

    def test_abgelegt_statt_geloescht(self) -> None:
        """**Der Kern.** Die Datei muss hinterher noch existieren."""
        self._paar()
        vorschlaege, _ = planen(self.archiv)
        getan, misslungen = ausfuehren(self.archiv, vorschlaege)

        self.assertEqual(getan, 1)
        self.assertEqual(misslungen, [])
        self.assertFalse((self.archiv / self.schlecht).exists())
        self.assertTrue((self.archiv / ABGELEGT / self.schlecht).is_file(),
                        "die Datei ist wirklich weg statt abgelegt")
        self.assertTrue((self.archiv / self.gut).is_file(),
                        "die bessere Fassung wurde angetastet")

    def test_das_protokoll_nennt_beide_seiten(self) -> None:
        import json

        self._paar()
        ausfuehren(self.archiv, planen(self.archiv)[0])
        zeilen = [json.loads(z) for z in
                  (self.archiv / PROTOKOLL).read_text("utf-8").splitlines()]
        self.assertEqual(len(zeilen), 1)
        self.assertEqual(zeilen[0]["abgelegt"], self.schlecht)
        self.assertEqual(zeilen[0]["behalten"], self.gut)
        self.assertIn("zusammengedrückt", zeilen[0]["grund"])

    def test_alben_und_schlagwoerter_werden_gerettet(self) -> None:
        """**Sonst räumt man stillschweigend ein Album leer.**

        Die schlechtere Fassung kann in einem Album stehen, in dem die
        bessere nicht steht – etwa weil sie aus einem anderen Takeout
        stammt.
        """
        gut, schlecht = self._paar()
        with Bestand(self.archiv) as bestand:
            bestand.album_zuordnen(schlecht, "Nordsee 2023")
            bestand.schlagwort_setzen(schlecht, "Strand", quelle="bild")
            bestand.fundort_merken(schlecht, "altes-takeout.zip", "a/b.jpg")
            bestand.sichern()

        ausfuehren(self.archiv, planen(self.archiv)[0])

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        alben = [n for (n,) in db.execute(
            "SELECT a.name FROM album a JOIN bild_album ba "
            "ON ba.album_id = a.id WHERE ba.bild_id = ?", (gut,))]
        self.assertIn("Nordsee 2023", alben)
        worte = [n for (n,) in db.execute(
            "SELECT s.name FROM schlagwort s JOIN bild_schlagwort bs "
            "ON bs.schlagwort_id = s.id WHERE bs.bild_id = ?", (gut,))]
        self.assertIn("Strand", worte)
        quellen = [q for (q,) in db.execute(
            "SELECT quelle FROM fundort WHERE bild_id = ?", (gut,))]
        self.assertIn("altes-takeout.zip", quellen)

    def test_die_zeile_der_abgelegten_faellt(self) -> None:
        gut, schlecht = self._paar()
        ausfuehren(self.archiv, planen(self.archiv)[0])
        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        self.assertIsNone(db.execute("SELECT id FROM bild WHERE id = ?",
                                     (schlecht,)).fetchone())
        self.assertIsNotNone(db.execute("SELECT id FROM bild WHERE id = ?",
                                        (gut,)).fetchone())

    def test_eine_fehlende_datei_stoppt_nichts(self) -> None:
        self._paar()
        vorschlaege, _ = planen(self.archiv)
        (self.archiv / self.schlecht).unlink()
        getan, misslungen = ausfuehren(self.archiv, vorschlaege)
        self.assertEqual(getan, 0)
        self.assertEqual(len(misslungen), 1)
        self.assertIn("nicht mehr da", misslungen[0])

    # -- Zurück ------------------------------------------------------------

    def test_zurueck_holt_alles_an_seinen_platz(self) -> None:
        self._paar()
        vorher = (self.archiv / self.schlecht).read_bytes()
        ausfuehren(self.archiv, planen(self.archiv)[0])

        zahl, fehler = zurueck(self.archiv)
        self.assertEqual(zahl, 1)
        self.assertEqual(fehler, [])
        self.assertTrue((self.archiv / self.schlecht).is_file())
        self.assertEqual((self.archiv / self.schlecht).read_bytes(), vorher,
                         "die zurückgeholte Datei hat sich verändert")

    def test_zurueck_holt_auch_die_datenbankzeile(self) -> None:
        """**Der Fehler vom 03.12.2026, und der Test, der fehlte.**

        Der Rückweg holte die Dateien zurück, die Datenbankzeilen aber
        nicht. Danach lagen 1.159 Fotos auf der Platte und waren in der
        Oberfläche unsichtbar – ein widersprüchlicher Zustand, den der
        Anwender von Hand hätte auflösen müssen. Die Tests prüften
        damals nur, ob die *Datei* wieder da ist.
        """
        gut, schlecht = self._paar()
        with Bestand(self.archiv) as bestand:
            bestand.album_zuordnen(schlecht, "Nordsee 2023")
            bestand.schlagwort_setzen(schlecht, "Strand", quelle="bild")
            bestand.sichern()

        ausfuehren(self.archiv, planen(self.archiv)[0])
        zurueck(self.archiv)

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        zeile = db.execute("SELECT id FROM bild WHERE pfad = ?",
                           (self.schlecht,)).fetchone()
        self.assertIsNotNone(
            zeile, "die Datei ist zurück, die Datenbankzeile nicht – "
                   "das Bild wäre in der Oberfläche unsichtbar")
        alben = [n for (n,) in db.execute(
            "SELECT a.name FROM album a JOIN bild_album ba "
            "ON ba.album_id = a.id WHERE ba.bild_id = ?", (zeile[0],))]
        self.assertIn("Nordsee 2023", alben)
        worte = [n for (n,) in db.execute(
            "SELECT s.name FROM schlagwort s JOIN bild_schlagwort bs "
            "ON bs.schlagwort_id = s.id WHERE bs.bild_id = ?", (zeile[0],))]
        self.assertIn("Strand", worte)

    def test_nach_dem_rueckweg_stimmen_datei_und_zeile_ueberein(self) -> None:
        """Die Zahl, an der es aufgefallen ist."""
        from wolkenernte.archiv import medien

        self._paar()
        ausfuehren(self.archiv, planen(self.archiv)[0])
        zurueck(self.archiv)

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        zeilen = db.execute("SELECT COUNT(*) FROM bild").fetchone()[0]
        self.assertEqual(len(medien(self.archiv)), zeilen)

    def test_ein_altes_protokoll_sagt_was_fehlt(self) -> None:
        """Protokolle von vor dieser Fassung kennen die Zeile nicht.

        Dann kommt die Datei zurück und der Anwender erfährt, dass er
        nachträglich erfassen muss – statt es nie zu erfahren.
        """
        import json

        self._paar()
        ausfuehren(self.archiv, planen(self.archiv)[0])
        protokoll = self.archiv / PROTOKOLL
        alt = [json.loads(z) for z in
               protokoll.read_text("utf-8").splitlines() if z.strip()]
        for eintrag in alt:
            eintrag.pop("zeile", None)
        protokoll.write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in alt) + "\n",
            "utf-8")

        zahl, fehler = zurueck(self.archiv)
        self.assertEqual(zahl, 1)
        self.assertEqual(fehler, [])
        self.assertTrue((self.archiv / self.schlecht).is_file())

        # Notdürftig, aber sichtbar: Zeile da, Alben vom Partner.
        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        zeile = db.execute("SELECT id FROM bild WHERE pfad = ?",
                           (self.schlecht,)).fetchone()
        self.assertIsNotNone(zeile, "auch ohne Protokollzeile muss das "
                                    "Bild wieder sichtbar werden")

    def test_zurueck_ueberschreibt_nichts(self) -> None:
        """Steht am alten Platz schon etwas, bleibt es stehen."""
        self._paar()
        ausfuehren(self.archiv, planen(self.archiv)[0])
        (self.archiv / self.schlecht).write_bytes(b"etwas anderes")

        zahl, fehler = zurueck(self.archiv)
        self.assertEqual(zahl, 0)
        self.assertIn("Platz schon belegt", fehler[0])
        self.assertEqual((self.archiv / self.schlecht).read_bytes(),
                         b"etwas anderes")

    def test_ohne_protokoll_sagt_es_das(self) -> None:
        zahl, fehler = zurueck(self.archiv)
        self.assertEqual(zahl, 0)
        self.assertIn("kein Protokoll", fehler[0])

    def test_nichts_zu_tun_ist_kein_fehler(self) -> None:
        self.assertEqual(ausfuehren(self.archiv, []), (0, []))


class OhneArchivKeinAbsturz(unittest.TestCase):
    def test_leeres_verzeichnis(self) -> None:
        leer = Path(tempfile.mkdtemp(prefix="we-bereinigen-leer-"))
        self.addCleanup(shutil.rmtree, leer, ignore_errors=True)
        self.assertEqual(planen(leer), ([], 0))
        self.assertEqual(ausfuehren(leer, []), (0, []))

    def test_ein_vorschlag_ist_lesbar(self) -> None:
        text = str(Vorschlag(behalten="a.jpg", ablegen="b.jpg",
                             grund="weil"))
        self.assertIn("b.jpg", text)
        self.assertIn("zugunsten von a.jpg", text)


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class WerWiderspricht(unittest.TestCase):
    """**Ein Widerspruch muss dauerhaft sein.**

    Wer tausend Entscheidungen durchsieht und bei dreißig
    widerspricht, soll das nicht beim nächsten Lauf wiederholen müssen.
    Eine Durchsicht, deren Ergebnis verfällt, ist vergebliche Mühe.
    """

    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-ausnahme-"))
        self.gut = "2024/a.jpg"
        self.schlecht = "2024/a-2.jpg"
        for pfad, guete, nummer in ((self.gut, 95, 11), (self.schlecht, 25, 12)):
            datei = self.archiv / pfad
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(_foto(1, guete=guete))
            with Bestand(self.archiv) as bestand:
                from wolkenernte.aehnlich import fingerabdruck

                kennung = bestand.bild_merken(
                    datei.stat().st_size, nummer, pfad=pfad)
                bestand.fingerabdruck_merken(kennung, fingerabdruck(datei))
                bestand.sichern()

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def test_eine_ausnahme_wird_uebergangen(self) -> None:
        from wolkenernte.bereinigen import ausnahmen_schreiben

        self.assertEqual(len(planen(self.archiv)[0]), 1)
        ausnahmen_schreiben(self.archiv, {self.schlecht})
        vorschlaege, gruppen = planen(self.archiv)
        self.assertEqual(gruppen, 1, "die Gruppe muss weiter gefunden werden")
        self.assertEqual(vorschlaege, [],
                         "die ausgenommene Fassung stand wieder zur "
                         "Wegräumung an")

    def test_lesen_und_schreiben_passen_zusammen(self) -> None:
        from wolkenernte.bereinigen import (
            ausnahmen_lesen,
            ausnahmen_schreiben,
        )

        self.assertEqual(ausnahmen_lesen(self.archiv), set())
        ausnahmen_schreiben(self.archiv, {"a/b.jpg", "c/d.jpg"})
        self.assertEqual(ausnahmen_lesen(self.archiv), {"a/b.jpg", "c/d.jpg"})

    def test_die_liste_ist_lesbar_und_erklaert_sich(self) -> None:
        """Eine Textdatei, die jeder Editor zeigt – keine Datenbank."""
        from wolkenernte.bereinigen import AUSGENOMMEN, ausnahmen_schreiben

        ausnahmen_schreiben(self.archiv, {"a/b.jpg"})
        text = (self.archiv / AUSGENOMMEN).read_text("utf-8")
        self.assertIn("a/b.jpg", text)
        self.assertIn("#", text, "ohne Erklärung weiß niemand, was das ist")

    def test_kommentarzeilen_sind_keine_pfade(self) -> None:
        from wolkenernte.bereinigen import AUSGENOMMEN, ausnahmen_lesen

        datei = self.archiv / AUSGENOMMEN
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text("# ein Hinweis\n\nnur/dieser.jpg\n", "utf-8")
        self.assertEqual(ausnahmen_lesen(self.archiv), {"nur/dieser.jpg"})


class DieKnappstenZuerst(unittest.TestCase):
    """Wer nach zwanzig Bildern aufhört, soll die heikelsten gesehen haben."""

    def test_der_abstand_misst_die_sicherheit(self) -> None:
        from wolkenernte.bereinigen import _abstand
        from wolkenernte.fassungen import Fassung

        knapp = _abstand(Fassung("a", 110, 100, 100),
                         Fassung("b", 100, 100, 100))
        deutlich = _abstand(Fassung("a", 300, 100, 100),
                            Fassung("b", 100, 100, 100))
        self.assertLess(knapp, deutlich)

    def test_mehr_pixel_zaehlt_vor_der_dateigroesse(self) -> None:
        from wolkenernte.bereinigen import _abstand
        from wolkenernte.fassungen import Fassung

        self.assertAlmostEqual(
            _abstand(Fassung("a", 100, 200, 200), Fassung("b", 100, 100, 100)),
            3.0)

    def test_null_stuerzt_nicht_ab(self) -> None:
        from wolkenernte.bereinigen import _abstand
        from wolkenernte.fassungen import Fassung

        self.assertEqual(
            _abstand(Fassung("a", 0, 0, 0), Fassung("b", 0, 0, 0)), 0.0)


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class DerFingerabdruckGehoertZurZeile(unittest.TestCase):
    """**Ohne ihn ist das Bild für die Doppelgängersuche unsichtbar.**

    Der erste Entwurf des Rückwegs vergaß ihn. Die Folge war still und
    böse: Nach dem Rückweg am 04.12.2026 fand der nächste Aufräumlauf
    nur noch 185 Gruppen statt 1.332 – die zurückgeholten Bilder
    zählten nicht mehr mit, und nichts hat das gemeldet. Ein Fehler,
    der nichts fehlschlagen lässt, sondern nur weniger findet, ist der
    unangenehmste von allen.
    """

    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-abdruck-"))
        self.gut = "2024/a.jpg"
        self.schlecht = "2024/a-2.jpg"
        for pfad, guete, nummer in ((self.gut, 95, 31), (self.schlecht, 25, 32)):
            datei = self.archiv / pfad
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(_foto(1, guete=guete))
            with Bestand(self.archiv) as bestand:
                from wolkenernte.aehnlich import fingerabdruck

                kennung = bestand.bild_merken(
                    datei.stat().st_size, nummer, pfad=pfad)
                bestand.fingerabdruck_merken(kennung, fingerabdruck(datei))
                bestand.sichern()

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def test_er_steht_in_den_gesicherten_spalten(self) -> None:
        from wolkenernte.bereinigen import SPALTEN

        self.assertIn("fingerabdruck", SPALTEN)

    def test_nach_dem_rueckweg_findet_der_plan_wieder_dieselbe_gruppe(self):
        """Der Test, der den stillen Verlust bemerkt."""
        vorher = len(planen(self.archiv)[0])
        self.assertEqual(vorher, 1)

        ausfuehren(self.archiv, planen(self.archiv)[0])
        zurueck(self.archiv)

        nachher, gruppen = planen(self.archiv)
        self.assertEqual(gruppen, 1,
                         "die Gruppe ist nach dem Rückweg verschwunden – "
                         "einer Zeile fehlt der Fingerabdruck")
        self.assertEqual(len(nachher), vorher)

    def test_auch_die_notduerftige_zeile_bekommt_einen(self) -> None:
        """Für Protokolle von vor dieser Fassung."""
        import json

        ausfuehren(self.archiv, planen(self.archiv)[0])
        protokoll = self.archiv / PROTOKOLL
        alt = [json.loads(z) for z in
               protokoll.read_text("utf-8").splitlines() if z.strip()]
        for eintrag in alt:
            eintrag.pop("zeile", None)
        protokoll.write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in alt) + "\n",
            "utf-8")
        zurueck(self.archiv)

        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        abdruck, = db.execute(
            "SELECT fingerabdruck FROM bild WHERE pfad = ?",
            (self.schlecht,)).fetchone()
        self.assertIsNotNone(abdruck)


@unittest.skipUnless(HAT_PILLOW, "ohne Pillow")
class EinzelnZurueckholen(unittest.TestCase):
    """Wer bei dreißig von tausend widerspricht, will dreißig zurück.

    **Nicht alles.** Sonst müsste er hinterher erneut aufräumen und
    käme wieder an denselben tausend Entscheidungen vorbei.
    """

    def setUp(self) -> None:
        self.archiv = Path(tempfile.mkdtemp(prefix="we-einzeln-"))
        self.paare = []
        # **Muster 1 bis 3, nicht 0 bis 2.** `_foto(0)` hat keinen
        # hellen Block und ist zu gleichförmig: Sein Fingerabdruck
        # gilt als nicht aussagekräftig, das Paar bildet keine Gruppe,
        # und der Test scheiterte an seinem eigenen Aufbau.
        for nummer in range(1, 4):
            gut = f"2024/b{nummer}.jpg"
            schlecht = f"2024/b{nummer}-2.jpg"
            for pfad, guete, kennzahl in ((gut, 95, 40 + nummer * 2),
                                          (schlecht, 25, 41 + nummer * 2)):
                datei = self.archiv / pfad
                datei.parent.mkdir(parents=True, exist_ok=True)
                datei.write_bytes(_foto(nummer, guete=guete))
                with Bestand(self.archiv) as bestand:
                    from wolkenernte.aehnlich import fingerabdruck

                    kennung = bestand.bild_merken(
                        datei.stat().st_size, kennzahl, pfad=pfad)
                    bestand.fingerabdruck_merken(kennung, fingerabdruck(datei))
                    bestand.sichern()
            self.paare.append((gut, schlecht))

    def tearDown(self) -> None:
        shutil.rmtree(self.archiv, ignore_errors=True)

    def _aufraeumen(self) -> None:
        vorschlaege, _ = planen(self.archiv)
        self.assertEqual(len(vorschlaege), 3, "Aufbau stimmt nicht")
        ausfuehren(self.archiv, vorschlaege)

    def test_nur_die_genannte_kommt_zurueck(self) -> None:
        self._aufraeumen()
        einer = self.paare[0][1]
        zahl, fehler = zurueck(self.archiv, {einer})
        self.assertEqual(zahl, 1)
        self.assertEqual(fehler, [])
        self.assertTrue((self.archiv / einer).is_file())
        for _, schlecht in self.paare[1:]:
            self.assertFalse((self.archiv / schlecht).exists(),
                             "zu viel zurückgeholt")

    def test_der_rest_bleibt_im_protokoll(self) -> None:
        """**Sonst läge der Papierkorb ohne Protokoll da.**

        Der erste Entwurf benannte das ganze Protokoll um, sobald
        irgendetwas zurückkam – beim Zurückholen einer einzelnen Datei
        hätte das den Rest der Einträge mitgenommen.
        """
        import json

        self._aufraeumen()
        zurueck(self.archiv, {self.paare[0][1]})
        rest = [json.loads(z) for z in
                (self.archiv / PROTOKOLL).read_text("utf-8").splitlines()
                if z.strip()]
        self.assertEqual(len(rest), 2)
        self.assertNotIn(self.paare[0][1], {e["abgelegt"] for e in rest})

    def test_das_zurueckgeholte_wird_festgehalten(self) -> None:
        import json

        self._aufraeumen()
        zurueck(self.archiv, {self.paare[0][1]})
        beiseite = self.archiv / ".wolkenernte/bereinigt-zurueckgeholt.jsonl"
        self.assertTrue(beiseite.is_file(),
                        "es muss nachvollziehbar bleiben, was zurückkam")
        zeilen = [json.loads(z) for z in
                  beiseite.read_text("utf-8").splitlines() if z.strip()]
        self.assertEqual([e["abgelegt"] for e in zeilen], [self.paare[0][1]])

    def test_die_zeile_kommt_auch_einzeln_mit(self) -> None:
        self._aufraeumen()
        einer = self.paare[0][1]
        zurueck(self.archiv, {einer})
        db = sqlite3.connect(self.archiv / ".wolkenernte/bestand.db")
        self.addCleanup(db.close)
        self.assertIsNotNone(
            db.execute("SELECT id FROM bild WHERE pfad = ?",
                       (einer,)).fetchone())

    def test_am_ende_verschwindet_das_protokoll(self) -> None:
        """Wenn nichts mehr abgelegt ist, hat es seinen Zweck erfüllt."""
        self._aufraeumen()
        for _, schlecht in self.paare:
            zurueck(self.archiv, {schlecht})
        self.assertFalse((self.archiv / PROTOKOLL).exists())

    def test_ohne_nur_kommt_weiterhin_alles(self) -> None:
        self._aufraeumen()
        zahl, _ = zurueck(self.archiv)
        self.assertEqual(zahl, 3)
        self.assertFalse((self.archiv / PROTOKOLL).exists())

    def test_ein_unbekannter_pfad_holt_nichts(self) -> None:
        self._aufraeumen()
        zahl, _ = zurueck(self.archiv, {"gibt/es/nicht.jpg"})
        self.assertEqual(zahl, 0)
        self.assertTrue((self.archiv / PROTOKOLL).is_file(),
                        "das Protokoll wurde grundlos angefasst")
