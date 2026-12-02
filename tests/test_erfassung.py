"""Woher ein Bild kam – auch aus einer Cloud.

**Darum gibt es diese Datei.** ``erfassen`` nahm nur Ordner entgegen;
für einen Cloudzugang gab es keinen Weg, Orte, Titel, Alben und
Fundorte in die Datenbank zu schreiben. Am echten Bestand sah man es:
Die Fundorttabelle kannte zwei Herkünfte, beide von der Platte – von
der Nextcloud stand dort nichts, obwohl Bilder von dort kamen.

**Bei einer Cloud wiegt das schwerer als bei einem Ordner auf der
Platte.** Nach dem Aufräumen ist die Cloud leer. Was hier nicht
festgehalten wurde, ist dann endgültig weg – anders als bei einem
Takeout-Archiv, das man noch einmal auspacken kann.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import unittest
import zlib
from pathlib import Path

from wolkenernte.bestand import Bestand
from wolkenernte.einrichten import einrichten
from wolkenernte.erfassung import albumname, archiv_lesen, erfassen, quellenname
from wolkenernte.rclone import Dienst, fassung, finden

try:
    import PIL  # noqa: F401
    _HAT_PILLOW = True
except ImportError:
    _HAT_PILLOW = False

_PROGRAMM = finden()
_FASSUNG = fassung(_PROGRAMM) if _PROGRAMM else None
ECHTES_RCLONE = _FASSUNG is not None and _FASSUNG.genuegt

try:
    from PIL import Image
    PILLOW = True
except ImportError:  # pragma: no cover
    PILLOW = False


def _jpeg(farbe: tuple[int, int, int]) -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (80, 60), farbe).save(puffer, format="JPEG")
    return puffer.getvalue()


class DerNameEinerQuelle(unittest.TestCase):
    """Er landet in der Datenbank und muss unterscheidbar bleiben."""

    def test_ein_ordner_heisst_wie_sein_ordner(self) -> None:
        self.assertEqual(quellenname(Path("/wo/auch/immer/Google Fotos")),
                         "Google Fotos")

    def test_eine_cloud_traegt_den_pfad_mit(self) -> None:
        """Wer aus zwei Ordnern derselben Cloud erntet, soll später
        noch sehen, aus welchem."""
        self.assertEqual(quellenname("meinewolke:Fotos"), "meinewolke:Fotos")
        self.assertNotEqual(quellenname("meinewolke:Fotos"),
                            quellenname("meinewolke:Bilder"))

    def test_der_zugangsname_darf_nicht_wegfallen(self) -> None:
        """**Der Fall, der eine erste Gegenprobe durchrutschen ließ.**

        ``Path("meinewolke:Fotos").name`` ergibt zufällig dasselbe wie
        die richtige Antwort – es steckt kein Schrägstrich darin. Erst
        bei einem Unterordner zeigt sich der Unterschied: Dort bliebe
        nur »2024« übrig, und aus welcher Cloud es kam, wäre für immer
        verloren.
        """
        self.assertEqual(quellenname("meinewolke:Fotos/2024"),
                         "meinewolke:Fotos/2024")

    def test_zwei_clouds_mit_gleichem_unterordner(self) -> None:
        """Zwei Anbieter, beide mit einem Ordner »Fotos/2024« – ohne
        den Zugangsnamen wären sie nicht auseinanderzuhalten."""
        self.assertNotEqual(quellenname("meinewolke:Fotos/2024"),
                            quellenname("Dropbox:Fotos/2024"))

    def test_die_ganze_cloud_ohne_pfad(self) -> None:
        self.assertEqual(quellenname("meinewolke:"), "meinewolke:")


@unittest.skipUnless(PILLOW, "Pillow nicht vorhanden")
class DasArchivWirdGelesen(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "2024").mkdir()
        (self.tmp / "2024" / "eins.jpg").write_bytes(_jpeg((10, 20, 30)))
        (self.tmp / "2024" / "zwei.jpg").write_bytes(_jpeg((200, 60, 40)))
        (self.tmp / "2024" / "notiz.txt").write_bytes(b"kein Bild")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_jedes_bild_mit_seinem_pfad(self) -> None:
        bekannt = archiv_lesen(self.tmp)
        self.assertEqual(sorted(bekannt.values()),
                         ["2024/eins.jpg", "2024/zwei.jpg"])

    def test_beiwerk_bleibt_draussen(self) -> None:
        self.assertEqual(len(archiv_lesen(self.tmp)), 2)

    def test_nur_die_passenden_groessen(self) -> None:
        """Über ein gewachsenes Archiv der Unterschied zwischen
        Sekunden und Minuten."""
        eine = (self.tmp / "2024" / "eins.jpg").stat().st_size
        bekannt = archiv_lesen(self.tmp, nur_groessen={eine})
        self.assertEqual(list(bekannt.values()), ["2024/eins.jpg"])

    def test_der_fortschritt_wird_gemeldet(self) -> None:
        gesehen: list[tuple[int, int]] = []
        archiv_lesen(self.tmp, lambda n, g: gesehen.append((n, g)))
        self.assertEqual(gesehen[-1], (2, 2))

    def test_der_zwischenspeicher_zaehlt_nicht_mit(self) -> None:
        """**Am echten Bestand passiert, 2026-09-09.**

        In ``.wolkenernte/vorschau/`` liegen Tausende JPEG-Dateien, und
        für ein ``rglob("*")`` sehen die aus wie Fotos. `erfassen` legte
        für 1.470 Vorschaubilder eine Datenbankzeile an. Kein Datenverlust
        – aber die Datenbank behauptete danach 16.294 Bilder, wo 14.821
        liegen, und dieselbe Verwechslung entscheidet an anderer Stelle
        darüber, ob in einer Cloud gelöscht werden darf.
        """
        vorschau = self.tmp / ".wolkenernte" / "vorschau" / "ab"
        vorschau.mkdir(parents=True)
        (vorschau / "abcdef.jpg").write_bytes(_jpeg((7, 7, 7)))
        self.assertEqual(sorted(archiv_lesen(self.tmp).values()),
                         ["2024/eins.jpg", "2024/zwei.jpg"])


@unittest.skipUnless(PILLOW, "Pillow nicht vorhanden")
class DerFortschrittKommtAn(unittest.TestCase):
    """**Ein Schritt, der Minuten dauert, darf nicht wie ein Absturz
    aussehen.**

    Am echten Bestand erlebt: Nach dem Holen aus der Cloud stand im
    Fenster »Herkunft wird festgehalten …«, der Balken auf 100 %, und
    dann acht Minuten nichts. Es war kein Absturz – `erfassen` liest zur
    Doppelgängerprüfung das ganze Archiv durch, bei 31 GB dauert das
    eben. Aber die Meldungen gingen in einen Papierkorb
    (`redirect_stdout`), und wer nicht in `/proc` nachsieht, hält das
    Fenster für tot.

    Auf der Kommandozeile fiel es nie auf, weil dort die Zeilen
    durchlaufen.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.archiv = self.tmp / "Archiv"
        (self.archiv / "2024").mkdir(parents=True)
        for nummer in range(6):
            (self.archiv / "2024" / f"IMG_{nummer}.jpg").write_bytes(
                _jpeg((20 + nummer * 30, 60, 40)))
        self.quelle = self.tmp / "Quelle"
        self.quelle.mkdir()
        (self.quelle / "neu.jpg").write_bytes(_jpeg((7, 7, 7)))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _melden(self):
        gemeldet: list[tuple[str, int, int]] = []
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            erfassen(self.archiv, [self.quelle],
                     melden=lambda was, n, g: gemeldet.append((was, n, g)))
        return gemeldet

    def test_es_wird_ueberhaupt_gemeldet(self) -> None:
        self.assertTrue(self._melden())

    def test_das_durchsehen_des_archivs_wird_benannt(self) -> None:
        """Damit dort nicht »Herkunft wird festgehalten« steht, während
        in Wirklichkeit einunddreißig Gigabyte gelesen werden."""
        abschnitte = {was for was, _, _ in self._melden()}
        self.assertIn("Archiv wird durchgesehen", abschnitte)

    def test_ohne_melden_laeuft_es_trotzdem(self) -> None:
        """Der Rückruf ist Kür – die Kommandozeile übergibt keinen."""
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(erfassen(self.archiv, [self.quelle]), 0)


@unittest.skipUnless(PILLOW, "Pillow nicht vorhanden")
class DasArchivAlsEigeneQuelle(unittest.TestCase):
    """`erfassen` ohne Quelle – für von Hand hineingelegte Bilder.

    **Der Anlass:** Nach der Zeitreparatur am echten Bestand fielen 51
    Dateien auf, zu denen es gar keine Datenbankzeile gab. Ohne Zeile
    bekommt ein Bild kein Schlagwort und keinen Titel; die Oberfläche
    zeigt es zwar, weil das Dateisystem die Wahrheit ist, aber die
    Datenbank kennt es nicht.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        # **Jedes Bild eine eigene Farbe.** Der erste Anlauf leitete sie
        # aus der Namenslänge ab – und »eins.jpg«, »zwei.jpg« und
        # »drei.jpg« sind alle acht Zeichen lang. Die drei Dateien waren
        # byteidentisch, das Archiv kannte sie als *ein* Bild, und der
        # Test schlug fehl, ohne dass am Programm etwas falsch war.
        for nummer, (ordner, name) in enumerate((
                ("2024/2024-03", "eins.jpg"),
                ("2024/2024-03", "zwei.jpg"),
                ("ohne-datum", "drei.jpg"))):
            ziel = self.tmp / ordner
            ziel.mkdir(parents=True, exist_ok=True)
            (ziel / name).write_bytes(_jpeg((20 + nummer * 70, 60, 40)))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_jede_datei_bekommt_eine_zeile(self) -> None:
        erfassen(self.tmp, [])
        with Bestand(self.tmp) as bestand:
            pfade = {z[0] for z in bestand.db.execute("SELECT pfad FROM bild")}
        self.assertEqual(pfade, {"2024/2024-03/eins.jpg",
                                 "2024/2024-03/zwei.jpg",
                                 "ohne-datum/drei.jpg"})

    def test_ohne_datum_wird_kein_album(self) -> None:
        """**Der Fehler, der das fast unbrauchbar gemacht hätte.**

        ``albumname()`` nimmt den letzten Ordner vor der Datei. Bei
        einer echten Quelle ist das ein Albumname; im Archiv heißt der
        Ordner für Bilder ohne Aufnahmedatum ``ohne-datum`` – und der
        wäre als Album durchgegangen, mit dreihundert Bildern darin.
        Die Jahresordner fängt die Jahresprüfung ab, dieser trägt keine
        Jahreszahl und rutschte durch.
        """
        self.assertIsNone(albumname("ohne-datum/IMG_1.jpg"))
        erfassen(self.tmp, [])
        with Bestand(self.tmp) as bestand:
            self.assertEqual(bestand.alben(), [])

    def test_jahresordner_bleiben_auch_kein_album(self) -> None:
        self.assertIsNone(albumname("2024/2024-03/eins.jpg"))
        self.assertIsNone(albumname("2024/eins.jpg"))

    def test_ein_zweiter_lauf_legt_nichts_doppelt_an(self) -> None:
        erfassen(self.tmp, [])
        erfassen(self.tmp, [])
        with Bestand(self.tmp) as bestand:
            anzahl = bestand.db.execute(
                "SELECT COUNT(*) FROM bild").fetchone()[0]
        self.assertEqual(anzahl, 3)

    def test_ohne_quelle_kein_fundort(self) -> None:
        """Ein Fundort sagt, *wo das Bild ursprünglich lag*. Das Archiv
        als eigenen Fundort einzutragen wäre eine Selbstverständlichkeit
        in vierzehntausend Zeilen."""
        erfassen(self.tmp, [])
        with Bestand(self.tmp) as bestand:
            self.assertEqual(
                bestand.db.execute(
                    "SELECT COUNT(*) FROM fundort").fetchone()[0], 0)

    def test_vorhandene_angaben_bleiben_stehen(self) -> None:
        """**Die eigentliche Gefahr.** Orte, Titel und Alben stehen nur
        hier; ein Lauf ohne Quelle darf sie nicht durch Leeres
        ersetzen."""
        datei = self.tmp / "2024/2024-03/eins.jpg"
        groesse = datei.stat().st_size
        summe = zlib.crc32(datei.read_bytes())
        with Bestand(self.tmp) as bestand:
            kennung = bestand.bild_merken(
                groesse, summe, pfad="2024/2024-03/eins.jpg",
                titel="Der Steg", ort=(53.5, 8.1), favorit=True)
            bestand.album_zuordnen(kennung, "Nordsee 2023")
            bestand.sichern()

        erfassen(self.tmp, [])

        with Bestand(self.tmp) as bestand:
            titel, breite, favorit = bestand.db.execute(
                "SELECT titel, breite, favorit FROM bild WHERE pfad = ?",
                ("2024/2024-03/eins.jpg",)).fetchone()
            self.assertEqual((titel, breite, favorit), ("Der Steg", 53.5, 1))
            self.assertEqual(bestand.alben(), [("Nordsee 2023", 1)])


@unittest.skipUnless(PILLOW and ECHTES_RCLONE, "Pillow oder rclone fehlt")
class EineCloudAlsQuelle(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "konf.conf").write_text("")

        self.inhalt = self.tmp / "wolke"
        (self.inhalt / "Urlaub").mkdir(parents=True)
        self.bilder = {"a.jpg": _jpeg((10, 20, 30)),
                       "Urlaub/b.jpg": _jpeg((200, 60, 40))}
        for name, daten in self.bilder.items():
            (self.inhalt / name).write_bytes(daten)

        # Dieselben Inhalte liegen schon im Archiv, anders benannt.
        self.archiv = self.tmp / "archiv"
        (self.archiv / "2024" / "2024-05").mkdir(parents=True)
        for nummer, daten in enumerate(self.bilder.values()):
            (self.archiv / "2024" / "2024-05" / f"anders-{nummer}.jpg"
             ).write_bytes(daten)

        self.dienst = Dienst.starten(self.tmp / "konf.conf")
        einrichten(self.dienst, "probe", "alias",
                   angaben={"remote": str(self.inhalt)})

    def tearDown(self) -> None:
        self.dienst.beenden()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _erfassen(self, quelle: str) -> None:
        import contextlib

        with contextlib.redirect_stdout(io.StringIO()):
            erfassen(self.archiv, [quelle], self.dienst)

    def test_die_herkunft_steht_in_der_datenbank(self) -> None:
        self._erfassen("probe:")
        with Bestand(self.archiv) as bestand:
            quellen = {q for q, in bestand.db.execute(
                "SELECT DISTINCT quelle FROM fundort")}
        self.assertEqual(quellen, {"probe:"})

    def test_der_pfad_in_der_cloud_wird_festgehalten(self) -> None:
        """Nach dem Aufräumen ist er das Einzige, was von dort übrig
        bleibt."""
        self._erfassen("probe:")
        with Bestand(self.archiv) as bestand:
            pfade = {p for p, in bestand.db.execute(
                "SELECT pfad FROM fundort")}
        self.assertEqual(pfade, {"a.jpg", "Urlaub/b.jpg"})

    def test_zwei_ordner_derselben_cloud_bleiben_unterscheidbar(self) -> None:
        self._erfassen("probe:Urlaub")
        with Bestand(self.archiv) as bestand:
            quellen = {q for q, in bestand.db.execute(
                "SELECT DISTINCT quelle FROM fundort")}
        self.assertEqual(quellen, {"probe:Urlaub"})

    def test_die_bilder_werden_dem_archiv_zugeordnet(self) -> None:
        """Über Größe und Prüfsumme, nicht über den Namen – im Archiv
        heißen sie anders."""
        self._erfassen("probe:")
        with Bestand(self.archiv) as bestand:
            pfade = {p for p, in bestand.db.execute(
                "SELECT pfad FROM bild WHERE pfad IS NOT NULL")}
        self.assertTrue(all(p.startswith("2024/") for p in pfade), pfade)


if __name__ == "__main__":
    unittest.main()


class OhneJsonFragtErfassenDasBild(unittest.TestCase):
    """Eine ZIP ohne Takeout-Struktur ließ das Datum verschwinden.

    **Am 02.12.2026 am eigenen Bestand erlebt.** Eine selbst gepackte
    ZIP – flache Pfade, kein ``Takeout/``-Ordner, keine JSON-Dateien –
    brachte 338 Bilder ins Archiv. ``ernten`` sortierte sie richtig
    nach ``2026-09``, ``2026-10`` und ``2026-11`` ein, denn es liest
    das EXIF. ``erfassen`` las nur die JSONs und schrieb deshalb
    **kein** Datum in die Datenbank.

    Das Ergebnis war besonders tückisch: Die Dateien lagen im richtigen
    Jahresordner und fehlten zugleich in jedem Zeitfilter. Die Zahl der
    undatierten Bilder stieg von 1.799 auf 2.137, also genau um 338 –
    daran war es zu sehen.
    """

    def setUp(self) -> None:
        self.ordner = Path(tempfile.mkdtemp(prefix="we-exif-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.ordner, ignore_errors=True)

    def _bild_mit_exif(self, pfad: Path, wann: str) -> None:
        """Ein JPEG, dessen EXIF einen Aufnahmezeitpunkt trägt."""
        from PIL import Image

        bild = Image.new("RGB", (64, 48), (120, 90, 60))
        exif = bild.getexif()
        exif[306] = wann                      # DateTime
        exif.get_ifd(0x8769)[36867] = wann    # DateTimeOriginal
        pfad.parent.mkdir(parents=True, exist_ok=True)
        bild.save(pfad, "JPEG", exif=exif)

    @unittest.skipUnless(_HAT_PILLOW, "ohne Pillow")
    def test_das_datum_kommt_aus_dem_exif(self) -> None:
        from wolkenernte.bestand import Bestand
        from wolkenernte.erfassung import erfassen

        quelle = self.ordner / "eigene-zip"
        self._bild_mit_exif(quelle / "IMG_20260925_070736931.jpg",
                            "2026:09:25 07:07:37")
        archiv = self.ordner / "archiv"
        archiv.mkdir()
        shutil.copy2(quelle / "IMG_20260925_070736931.jpg",
                     archiv / "IMG_20260925_070736931.jpg")

        erfassen(archiv, [quelle])

        bestand = Bestand(archiv)
        self.addCleanup(bestand.db.close)
        zeile = bestand.db.execute(
            "SELECT aufgenommen FROM bild WHERE aufgenommen IS NOT NULL"
        ).fetchone()
        self.assertIsNotNone(
            zeile, "kein einziges Bild mit Datum – genau der Fehler vom "
                   "02.12.2026: richtig einsortiert, aber ohne Datum in "
                   "der Datenbank")
        self.assertTrue(zeile[0].startswith("2026-09-25"), zeile[0])

    @unittest.skipUnless(_HAT_PILLOW, "ohne Pillow")
    def test_ein_vorhandenes_datum_wird_nicht_angetastet(self) -> None:
        """Das EXIF ist die Rückfallebene, nicht die bessere Quelle.

        Googles JSON kennt den Zeitpunkt der Aufnahme auch dann, wenn
        das Bild unterwegs sein EXIF verloren hat – etwa nach einer
        Bearbeitung.
        """
        from datetime import datetime, timezone

        from wolkenernte.bestand import Bestand
        from wolkenernte.erfassung import erfassen

        quelle = self.ordner / "eigene-zip"
        datei = quelle / "IMG_20260925_070736931.jpg"
        self._bild_mit_exif(datei, "2026:09:25 07:07:37")
        archiv = self.ordner / "archiv"
        archiv.mkdir()
        shutil.copy2(datei, archiv / datei.name)

        bestand = Bestand(archiv)
        bestand.bild_merken(
            datei.stat().st_size, 1234,
            aufgenommen=datetime(2020, 1, 1, 12, tzinfo=timezone.utc))
        bestand.sichern()
        bestand.db.close()

        erfassen(archiv, [quelle])

        bestand = Bestand(archiv)
        self.addCleanup(bestand.db.close)
        zeiten = [z for z, in bestand.db.execute(
            "SELECT aufgenommen FROM bild WHERE aufgenommen IS NOT NULL")]
        self.assertTrue(any(z.startswith("2020-01-01") for z in zeiten),
                        f"das ältere Datum wurde überschrieben: {zeiten}")

    def test_videos_werden_nicht_durchgelesen(self) -> None:
        """Ein Video hat kein EXIF; es dafür zu lesen kostet nur Zeit.

        Bei 8 MB je Datei ist das kein theoretischer Einwand.
        """
        from wolkenernte.erfassung import _zeit_aus_dem_bild

        class Attrappe:
            gelesen: list[str] = []

            def lesen(self, pfad):
                self.gelesen.append(pfad)
                return b""

        quelle = Attrappe()
        self.assertIsNone(_zeit_aus_dem_bild(quelle, "VID_20261004.mp4"))
        self.assertEqual(quelle.gelesen, [])

    def test_eine_unlesbare_datei_stoppt_nichts(self) -> None:
        from wolkenernte.erfassung import _zeit_aus_dem_bild

        class Kaputt:
            def lesen(self, pfad):
                raise OSError("geht nicht")

        self.assertIsNone(_zeit_aus_dem_bild(Kaputt(), "a.jpg"))
