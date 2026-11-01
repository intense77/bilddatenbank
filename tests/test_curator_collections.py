"""
Unit- und Integrationstests für persistente Kuratoren-Mappen und Druckerei-ZIP Export.
"""

import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from PIL import Image

from app.services.metadata_db import MetadataDatabase
from app.services.collection_service import CollectionService


class TestCuratorCollections(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_collections.db"
        self.db = MetadataDatabase(db_path=self.db_path)

        # CollectionService mit Test-DB instanziieren
        self.service = CollectionService()
        self.service.db = self.db

        # Test-Bilder anlegen
        self.img1_path = Path(self.temp_dir.name) / "altar_1920.jpg"
        img1 = Image.new("RGB", (600, 400), color=(180, 120, 80))
        img1.save(self.img1_path)

        self.img2_path = Path(self.temp_dir.name) / "bischof_portraet.png"
        img2 = Image.new("RGB", (300, 300), color=(50, 80, 120))
        img2.save(self.img2_path)

        # Metadaten in SQLite anlegen
        self.db.upsert_metadata(
            file_path=str(self.img1_path),
            file_name=self.img1_path.name,
            signature="AB-1920-04",
            title="Hochaltar St. Martin",
            date="1920",
            creator="Atelier Huber",
            description="Historische Aufnahme vor dem Umbau",
            persons=json.dumps(["Pfarrer Maier"]),
        )

        self.db.upsert_metadata(
            file_path=str(self.img2_path),
            file_name=self.img2_path.name,
            signature="KB-1935-12",
            title="Bischof bei der Firmung",
            date="1935",
            creator="Fotograf Müller",
            description="Festgottesdienst",
            persons=json.dumps(["Bischof Johann", "Kaplan Weber"]),
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_and_list_collections(self):
        """Testet das Anlegen und Auflisten von Kuratoren-Mappen."""
        coll = self.db.create_collection(
            name="Ausstellung Sakrale Kunst 2026",
            description="Auswahl für den Ausstellungskatalog",
            created_by="archivar_test",
        )
        self.assertIsNotNone(coll.get("id"))
        self.assertEqual(coll.get("name"), "Ausstellung Sakrale Kunst 2026")

        # Liste abrufen
        all_colls = self.db.list_collections()
        self.assertEqual(len(all_colls), 1)
        self.assertEqual(all_colls[0]["id"], coll["id"])
        self.assertEqual(all_colls[0]["item_count"], 0)

    def test_add_and_get_collection_items(self):
        """Testet das Hinzufügen von Bildern und das Auslesen inklusive Metadaten."""
        coll = self.db.create_collection(name="Mappe Liturgica")
        coll_id = coll["id"]

        # Bilder hinzufügen
        added = self.db.add_items_to_collection(coll_id, [
            {"file_path": str(self.img1_path), "notes": "Umschlagbild"},
            {"file_path": str(self.img2_path), "notes": "Innenteil"},
        ])
        self.assertEqual(added, 2)

        # Mappe im Detail abrufen
        detailed = self.db.get_collection(coll_id)
        self.assertIsNotNone(detailed)
        self.assertEqual(detailed["item_count"], 2)
        self.assertEqual(len(detailed["items"]), 2)

        # Metadaten-Anreicherung prüfen
        item1 = detailed["items"][0]
        self.assertEqual(item1["signature"], "AB-1920-04")
        self.assertEqual(item1["title"], "Hochaltar St. Martin")
        self.assertEqual(item1["collection_item_notes"], "Umschlagbild")
        self.assertIn("Pfarrer Maier", item1["persons"])

        # Preview-Image prüfen
        self.assertEqual(detailed["preview_image"], str(self.img1_path))

    def test_update_and_remove_items(self):
        """Testet das Aktualisieren von Metadaten und das Entfernen einzelner Bilder."""
        coll = self.db.create_collection(name="Originalname", description="Alte Notiz")
        coll_id = coll["id"]

        self.db.add_items_to_collection(coll_id, [str(self.img1_path), str(self.img2_path)])
        self.assertEqual(self.db.get_collection(coll_id)["item_count"], 2)

        # Ein Bild entfernen
        success = self.db.remove_item_from_collection(coll_id, str(self.img1_path))
        self.assertTrue(success)

        detailed = self.db.get_collection(coll_id)
        self.assertEqual(detailed["item_count"], 1)
        self.assertEqual(detailed["items"][0]["file_path"], str(self.img2_path))

        # Titel aktualisieren
        self.db.update_collection(coll_id, name="Neuer Name", description="Neue Beschreibung")
        updated = self.db.get_collection(coll_id)
        self.assertEqual(updated["name"], "Neuer Name")
        self.assertEqual(updated["description"], "Neue Beschreibung")

    def test_delete_collection(self):
        """Testet das Löschen einer Mappe (Originalbilder bleiben unberührt)."""
        coll = self.db.create_collection(name="Zu löschende Mappe")
        coll_id = coll["id"]
        self.db.add_items_to_collection(coll_id, [str(self.img1_path)])

        deleted = self.db.delete_collection(coll_id)
        self.assertTrue(deleted)
        self.assertIsNone(self.db.get_collection(coll_id))

        # Masterbild existiert weiterhin auf Dateisystem
        self.assertTrue(self.img1_path.is_file())

    def test_publication_zip_generation(self):
        """Testet die Generierung des vollständigen Druckerei- & Publikations-ZIP-Pakets."""
        from app.core.config import settings

        # Temporären Pfad als autorisiertes Archiv-Verzeichnis registrieren
        if str(self.temp_dir.name) not in settings.ALLOWED_IMAGE_DIRS:
            settings.ALLOWED_IMAGE_DIRS.append(str(self.temp_dir.name))

        coll = self.db.create_collection(
            name="Druckfreigabe Ausstellung",
            description="Bilder für den Katalogband",
        )
        coll_id = coll["id"]

        self.db.add_items_to_collection(coll_id, [
            {"file_path": str(self.img1_path), "notes": "Farbabgleich beachten"},
            {"file_path": str(self.img2_path), "notes": "Doppelseite"},
        ])

        # Druckerei-ZIP erzeugen
        zip_bytes = self.service.generate_publication_zip(
            collection_id=coll_id,
            archive_name="Bistumsarchiv Test",
            include_pdf=True,
            include_csv=True,
        )

        self.assertGreater(len(zip_bytes), 1000)

        # ZIP-Inhalt validieren
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            file_list = zf.namelist()

            # Master-Originale prüfen
            master_files = [f for f in file_list if f.startswith("master/")]
            self.assertEqual(len(master_files), 2)
            self.assertTrue(any("AB-1920-04" in f for f in master_files))

            # Bildnachweis CSV prüfen
            self.assertIn("bildnachweis.csv", file_list)
            csv_content = zf.read("bildnachweis.csv").decode("utf-8-sig")
            self.assertIn("Bistumsarchiv Test", csv_content)
            self.assertIn("Hochaltar St. Martin", csv_content)
            self.assertIn("AB-1920-04", csv_content)

            # Bildnachweis PDF prüfen
            self.assertIn("bildnachweis.pdf", file_list)
            pdf_bytes = zf.read("bildnachweis.pdf")
            self.assertTrue(pdf_bytes.startswith(b"%PDF"))

            # JSON-Metadaten prüfen
            self.assertIn("archiv_metadaten.json", file_list)
            meta = json.loads(zf.read("archiv_metadaten.json").decode("utf-8"))
            self.assertEqual(meta["collection_name"], "Druckfreigabe Ausstellung")
            self.assertEqual(meta["total_images"], 2)

            # LIESMICH_DRUCKEREI.txt prüfen
            self.assertIn("LIESMICH_DRUCKEREI.txt", file_list)
            readme = zf.read("LIESMICH_DRUCKEREI.txt").decode("utf-8")
            self.assertIn("PUBLIKATIONS-PAKET", readme)
            self.assertIn("Farbräume", readme)


if __name__ == "__main__":
    unittest.main()
