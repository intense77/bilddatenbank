"""
Unit- und Integrationstests für Serien- und Stapel-Metadatenbearbeitung (Batch Cataloguing).
Testet MetadataDatabase.batch_apply_metadata und XmpService Sidecar-Synchronisation.
"""

import os
import tempfile
import unittest
from pathlib import Path
from PIL import Image

from app.services.metadata_db import MetadataDatabase
from app.services.xmp_service import XmpService


class TestBatchMetadata(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_batch.db"
        self.db = MetadataDatabase(db_path=self.db_path)
        self.xmp_service = XmpService()

        # 3 Test-Bilder anlegen
        self.img1 = Path(self.temp_dir.name) / "img1.jpg"
        self.img2 = Path(self.temp_dir.name) / "img2.jpg"
        self.img3 = Path(self.temp_dir.name) / "img3.jpg"

        for p in (self.img1, self.img2, self.img3):
            im = Image.new("RGB", (200, 200), color=(100, 150, 200))
            im.save(p)

        # Initiale Metadaten einfügen
        self.db.upsert_metadata(
            file_path=str(self.img1),
            file_name=self.img1.name,
            signature="SIG-001",
            title="Altes Bild 1",
            date="1910",
            creator="Atelier Alt",
            description="Ursprüngliche Notiz 1",
            persons='["Person A"]',
            keywords='["Kirche", "Gotik"]',
        )
        self.db.upsert_metadata(
            file_path=str(self.img2),
            file_name=self.img2.name,
            signature="SIG-002",
            title="Altes Bild 2",
            date="1915",
            creator="Unbekannt",
            description="Ursprüngliche Notiz 2",
            persons='["Person B"]',
            keywords='["Kirche", "Barock"]',
        )
        self.db.upsert_metadata(
            file_path=str(self.img3),
            file_name=self.img3.name,
            signature="SIG-003",
            title="Altes Bild 3",
            date="1920",
            creator="Fotograf C",
            description="",
            persons='[]',
            keywords='[]',
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_batch_upsert_title_and_date(self):
        """Testet simultanes Setzen von Titel und Datierung für mehrere Bilder."""
        paths = [str(self.img1), str(self.img2)]
        updated = self.db.batch_apply_metadata(
            paths=paths,
            title="Gemeinsame Prozession",
            apply_title=True,
            date="ca. 1925",
            apply_date=True,
        )
        self.assertEqual(updated, 2)

        meta1 = self.db.get_metadata(str(self.img1))
        meta2 = self.db.get_metadata(str(self.img2))
        meta3 = self.db.get_metadata(str(self.img3))

        self.assertEqual(meta1["title"], "Gemeinsame Prozession")
        self.assertEqual(meta1["date"], "ca. 1925")
        self.assertEqual(meta1["creator"], "Atelier Alt")  # unverändert
        self.assertEqual(meta1["signature"], "SIG-001")  # Signatur unverändert

        self.assertEqual(meta2["title"], "Gemeinsame Prozession")
        self.assertEqual(meta2["date"], "ca. 1925")
        self.assertEqual(meta2["creator"], "Unbekannt")  # unverändert
        self.assertEqual(meta2["signature"], "SIG-002")

        # img3 war nicht Teil des Batches
        self.assertEqual(meta3["title"], "Altes Bild 3")
        self.assertEqual(meta3["date"], "1920")

    def test_batch_upsert_creator(self):
        """Testet das Setzen eines gemeinsamen Urhebers/Fotografen."""
        paths = [str(self.img1), str(self.img2), str(self.img3)]
        updated = self.db.batch_apply_metadata(
            paths=paths,
            creator="Diözesanbildstelle",
            apply_creator=True,
        )
        self.assertEqual(updated, 3)

        for p in paths:
            meta = self.db.get_metadata(p)
            self.assertEqual(meta["creator"], "Diözesanbildstelle")

    def test_batch_upsert_persons_append_mode(self):
        """Testet das Anhängen von Personen ohne Duplikate."""
        paths = [str(self.img1), str(self.img2)]
        updated = self.db.batch_apply_metadata(
            paths=paths,
            persons=["Person A", "Bischof Müller"],
            apply_persons=True,
            persons_mode="append",
        )
        self.assertEqual(updated, 2)

        meta1 = self.db.get_metadata(str(self.img1))
        meta2 = self.db.get_metadata(str(self.img2))

        p1 = meta1.get("persons") or []
        p2 = meta2.get("persons") or []

        # img1 hatte bereits 'Person A', sollte keine Duplikate enthalten
        self.assertIn("Person A", p1)
        self.assertIn("Bischof Müller", p1)
        self.assertEqual(len(p1), 2)

        # img2 hatte 'Person B', erhält 'Person A' und 'Bischof Müller'
        self.assertIn("Person B", p2)
        self.assertIn("Person A", p2)
        self.assertIn("Bischof Müller", p2)
        self.assertEqual(len(p2), 3)

    def test_batch_upsert_persons_replace_mode(self):
        """Testet das vollständige Ersetzen der Personenliste."""
        paths = [str(self.img1), str(self.img2)]
        self.db.batch_apply_metadata(
            paths=paths,
            persons=["Neuer Zeuge 1", "Neuer Zeuge 2"],
            apply_persons=True,
            persons_mode="replace",
        )

        meta1 = self.db.get_metadata(str(self.img1))
        meta2 = self.db.get_metadata(str(self.img2))

        p1 = meta1.get("persons") or []
        p2 = meta2.get("persons") or []

        self.assertEqual(set(p1), {"Neuer Zeuge 1", "Neuer Zeuge 2"})
        self.assertEqual(set(p2), {"Neuer Zeuge 1", "Neuer Zeuge 2"})

    def test_batch_upsert_keywords_and_description_append(self):
        """Testet Schlagworte- und Notizen-Ergänzung."""
        paths = [str(self.img1), str(self.img3)]
        self.db.batch_apply_metadata(
            paths=paths,
            keywords=["Restaurierung", "Kirche"],
            apply_keywords=True,
            keywords_mode="append",
            description="Konvolut-Ergänzung 2026.",
            apply_description=True,
            description_mode="append",
        )

        meta1 = self.db.get_metadata(str(self.img1))
        meta3 = self.db.get_metadata(str(self.img3))

        kw1 = meta1.get("keywords") or []
        self.assertIn("Kirche", kw1)
        self.assertIn("Gotik", kw1)
        self.assertIn("Restaurierung", kw1)
        self.assertEqual(len(kw1), 3)  # 'Kirche' nicht doppelt

        self.assertIn("Ursprüngliche Notiz 1", meta1["description"])
        self.assertIn("Konvolut-Ergänzung 2026.", meta1["description"])

        kw3 = meta3.get("keywords") or []
        self.assertEqual(set(kw3), {"Restaurierung", "Kirche"})
        self.assertEqual(meta3["description"], "Konvolut-Ergänzung 2026.")

    def test_batch_upsert_xmp_sidecar_generation(self):
        """Testet die Erzeugung nicht-destruktiver XMP-Sidecars für Batch-Bilder."""
        paths = [str(self.img1), str(self.img2)]
        self.db.batch_apply_metadata(
            paths=paths,
            title="Archivbestand Kloster",
            apply_title=True,
            date="1928",
            apply_date=True,
            creator="Pater Anselm",
            apply_creator=True,
            keywords=["Kloster", "Bibliothek"],
            apply_keywords=True,
            keywords_mode="replace",
        )

        # XMP Sidecars schreiben wie im Endpoint
        for p in paths:
            meta = self.db.get_metadata(p)
            xmp_path = Path(p).with_suffix(".xmp")
            kw_list = meta.get("keywords") or []
            xmp_content = self.xmp_service.generate_xmp_content(
                file_path=p,
                title=meta.get("title"),
                date=meta.get("date"),
                creator=meta.get("creator"),
                keywords=kw_list,
            )
            with open(xmp_path, "w", encoding="utf-8") as f:
                f.write(xmp_content)

            self.assertTrue(xmp_path.exists())
            content = xmp_path.read_text(encoding="utf-8")
            self.assertIn("Archivbestand Kloster", content)
            self.assertIn("1928", content)
            self.assertIn("Pater Anselm", content)
            self.assertIn("Bibliothek", content)

    def test_batch_empty_paths_and_no_active_fields(self):
        """Testet Grenzfälle: leere Liste und deaktivierte Felder."""
        # Keine Pfade
        res = self.db.batch_apply_metadata(paths=[], title="Test", apply_title=True)
        self.assertEqual(res, 0)

        # Keine aktiven Felder
        res2 = self.db.batch_apply_metadata(
            paths=[str(self.img1)],
            title="Test",
            apply_title=False,
            date="1920",
            apply_date=False,
        )
        self.assertEqual(res2, 0)


if __name__ == "__main__":
    unittest.main()
