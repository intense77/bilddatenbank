"""
Unittests für Phase 3:
- Meilenstein 3.1: Findbuch-Synchronisation & externer Ingest (FindbuchSyncService, CSV/TSV/EAD-Parsing, 100% Read-Only)
- Meilenstein 3.2: Pfarreien-Kataster & Visuelle Georeferenzierung (GazetteerService, Haversine, Sakralbau-Typen, Umkreissuche)
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from app.services.metadata_db import MetadataDatabase
from app.services.findbuch_sync_service import FindbuchSyncService
from app.services.gazetteer_service import (
    GazetteerService,
    haversine_distance_km,
    SACRAL_BUILDING_TYPES,
)


class TestFindbuchSyncAndGazetteer(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_phase3_")
        self.db_path = os.path.join(self.test_dir, "test_archive.db")
        self.db = MetadataDatabase(db_path=self.db_path)

        # Patch metadata_db in services to use test database
        self.findbuch_service = FindbuchSyncService()
        self.gazetteer_service = GazetteerService()

        # Temporäre Bilddateien anlegen
        self.img1_path = os.path.join(self.test_dir, "REG_1910_001.jpg")
        self.img2_path = os.path.join(self.test_dir, "MUC_1925_042.jpg")
        self.img3_path = os.path.join(self.test_dir, "ALT_1890_100.jpg")

        for p in [self.img1_path, self.img2_path, self.img3_path]:
            Path(p).write_bytes(b"TEST_IMAGE_BYTES")

        # In DB registrieren
        self.db.upsert_metadata(
            file_path=self.img1_path,
            file_name="REG_1910_001.jpg",
            signature="BIST-REG-1910-001",
            title="Alter Dom Regensburg",
        )
        self.db.upsert_metadata(
            file_path=self.img2_path,
            file_name="MUC_1925_042.jpg",
            signature="MUC-FRAUENKIRCHE-42",
            title="Frauenkirche München",
        )
        self.db.upsert_metadata(
            file_path=self.img3_path,
            file_name="ALT_1890_100.jpg",
            signature="ALTOETTING-0100",
            title="Gnadenkapelle Altötting",
        )

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_findbuch_csv_tsv_parsing(self):
        """Testet das Parsen von CSV und TSV mit verschiedenen Delimitern und deutschen Headern."""
        csv_data = """Signatur;Altsignatur;Aktentitel;Datierung;Fotograf;Enthält;Sperrfrist;Dateiname
BIST-REG-1910-001;Alt-12;Dom St. Peter Innenansicht;1910-05-12;Atelier Brandl;Hochaltar und Chorgestühl;2030;REG_1910_001.jpg
MUC-FRAUENKIRCHE-42;;Blick auf Frauenkirche;1925;Heinrich Müller;Südturm und Marktplatz;;MUC_1925_042.jpg
"""
        records = self.findbuch_service.parse_tabular_content(csv_data, delimiter=";")
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["signature"], "BIST-REG-1910-001")
        self.assertEqual(records[0]["old_signature"], "Alt-12")
        self.assertEqual(records[0]["title"], "Dom St. Peter Innenansicht")
        self.assertEqual(records[0]["date"], "1910-05-12")
        self.assertEqual(records[0]["creator"], "Atelier Brandl")
        self.assertEqual(records[0]["embargo_until"], "2030")
        self.assertEqual(records[0]["file_name"], "REG_1910_001.jpg")

        # TSV Test
        tsv_data = "Signatur\tTitel\tDatum\tDateiname\nALTOETTING-0100\tWallfahrt Altötting\t1890\tALT_1890_100.jpg"
        tsv_records = self.findbuch_service.parse_tabular_content(tsv_data, delimiter="\t")
        self.assertEqual(len(tsv_records), 1)
        self.assertEqual(tsv_records[0]["signature"], "ALTOETTING-0100")
        self.assertEqual(tsv_records[0]["title"], "Wallfahrt Altötting")

    def test_findbuch_ead_xml_parsing(self):
        """Testet das Parsen von standardkonformem EAD3-XML."""
        ead_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ead xmlns="http://ead3.archivists.org/schema/">
  <control><recordid>findbuch_01</recordid></control>
  <archdesc level="collection">
    <dsc>
      <c level="item" id="c001">
        <did>
          <unitid label="Archivsignatur">BIST-REG-1910-001</unitid>
          <unitid label="Altsignatur">Rep-A-99</unitid>
          <unittitle>Gotischer Dom Regensburg</unittitle>
          <unitdate normal="1910">1910</unitdate>
          <origination>Bischöfliches Archiv</origination>
          <dao href="REG_1910_001.jpg" />
        </did>
        <scopecontent><p>Originale Glasplatte aus Nachlass.</p></scopecontent>
        <accessrestrict><p>Gesperrt bis 2040 gemäß KDG.</p></accessrestrict>
      </c>
    </dsc>
  </archdesc>
</ead>
"""
        records = self.findbuch_service.parse_ead_xml(ead_xml)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["signature"], "BIST-REG-1910-001")
        self.assertEqual(rec["old_signature"], "Rep-A-99")
        self.assertEqual(rec["title"], "Gotischer Dom Regensburg")
        self.assertEqual(rec["date"], "1910")
        self.assertEqual(rec["file_name"], "REG_1910_001.jpg")
        self.assertEqual(rec["embargo_until"], "2040")
        self.assertIn("Glasplatte", rec["description"])

    def test_findbuch_preview_and_apply_sync(self):
        """Testet Preview und deklaratives Read-Only Anwenden eines Findbuchs."""
        # Monkey patch metadata_db in findbuch_service to point to test_db
        self.findbuch_service._get_database_images = lambda: [
            dict(r) for r in self.db._get_connection().execute("SELECT * FROM metadata;").fetchall()
        ]

        from unittest.mock import patch
        with patch("app.services.findbuch_sync_service.metadata_db", self.db):
            csv_content = """Signatur;Aktentitel;Datierung;Urheber;Dateiname
BIST-REG-1910-001;Regensburger Domchor;1910;Hofphotograph;REG_1910_001.jpg
MUC-FRAUENKIRCHE-42;Blick auf die Frauenkirche München;1925;Atelier Elvira;MUC_1925_042.jpg
NICHT-VORHANDEN;Unbekanntes Bild;1900;Niemand;unbekannt.jpg
"""
            # 1. Preview
            preview = self.findbuch_service.preview_sync(csv_content, "test_findbuch.csv")
            self.assertEqual(preview["total_findbuch_records"], 3)
            self.assertEqual(preview["matched_images_count"], 2)
            self.assertEqual(preview["unmatched_records_count"], 1)

            # 2. Apply Sync (Read-Only auf Master-Storage)
            res = self.findbuch_service.apply_sync(
                csv_content,
                "test_findbuch.csv",
                overwrite_existing=True,
                operator="test_archivist",
            )
            self.assertEqual(res["updated_count"], 2)

            # 3. Datenbank prüfen
            reg_meta = self.db.get_metadata(self.img1_path)
            self.assertEqual(reg_meta["title"], "Regensburger Domchor")
            self.assertEqual(reg_meta["creator"], "Hofphotograph")
            self.assertEqual(reg_meta["date"], "1910")

            # 4. Bilddatei auf Festplatte unberührt prüfen
            self.assertEqual(Path(self.img1_path).read_bytes(), b"TEST_IMAGE_BYTES")

            # 5. Audit Log prüfen
            audit_logs = self.db.get_audit_logs(limit=10)
            findbuch_logs = [l for l in audit_logs if l["action"] == "FINDBUCH_SYNC"]
            self.assertTrue(len(findbuch_logs) > 0)
            self.assertEqual(findbuch_logs[0]["operator"], "test_archivist")

    def test_parish_gazetteer_and_territorial_tree(self):
        """Testet Pfarreien-Kataster, Seeding, CRUD und den territorialen Hierarchie-Baum."""
        # Seeding prüfen
        all_entries = self.db.get_parish_gazetteer(limit=100)
        self.assertGreaterEqual(len(all_entries), 20)

        # Nach Bistum filtern
        reg_entries = self.db.get_parish_gazetteer(diocese="Bistum Regensburg")
        self.assertTrue(all(e["diocese"] == "Bistum Regensburg" for e in reg_entries))
        self.assertTrue(any(e["church_name"] == "Dom St. Peter" for e in reg_entries))

        # Neue Pfarrei hinzufügen
        new_id = self.db.add_parish_gazetteer_entry(
            diocese="Bistum Regensburg",
            deanery="Dekanat Cham",
            parish="St. Jakob Cham",
            church_name="Pfarrkirche St. Jakob",
            patronage="Hl. Jakobus",
            latitude=49.2185,
            longitude=12.6631,
            building_type="Pfarrkirche",
            description="Gotische Stadtpfarrkirche.",
        )
        self.assertGreater(new_id, 0)
        single = self.db.get_parish_entry(new_id)
        self.assertIsNotNone(single)
        self.assertEqual(single["church_name"], "Pfarrkirche St. Jakob")

        # Hierarchie-Baum prüfen
        tree = self.db.get_gazetteer_tree()
        self.assertIn("Bistum Regensburg", tree)
        self.assertIn("Dekanat Regensburg-Stadt", tree["Bistum Regensburg"])
        churches = tree["Bistum Regensburg"]["Dekanat Regensburg-Stadt"]
        self.assertTrue(any(c["church_name"] == "Dom St. Peter" for c in churches))

    def test_haversine_and_nearest_church(self):
        """Testet Haversine-Distanzberechnung und Offline Nächste-Kirche-Ermittlung."""
        # Distanz Regensburg Dom (49.0195, 12.0978) zu St. Emmeram (49.0150, 12.0933)
        dist = haversine_distance_km(49.0195, 12.0978, 49.0150, 12.0933)
        # Liegt ca. 0.60 km auseinander
        self.assertAlmostEqual(dist, 0.60, delta=0.15)

        from unittest.mock import patch
        with patch("app.services.gazetteer_service.metadata_db", self.db):
            # Punkt direkt am Regensburger Dom
            nearest = self.gazetteer_service.find_nearest_church(49.0194, 12.0977, max_distance_km=1.0)
            self.assertIsNotNone(nearest)
            self.assertEqual(nearest["church_name"], "Dom St. Peter")
            self.assertLess(nearest["distance_km"], 0.1)

    def test_image_georeferencing_and_geo_radius_search(self):
        """Testet Zuweisung von Koordinaten und Umkreissuche."""
        from unittest.mock import patch
        with patch("app.services.gazetteer_service.metadata_db", self.db):
            # 1. Einzelnes Bild georeferenzieren (Dom St. Peter)
            success = self.gazetteer_service.georeference_image(
                file_path=self.img1_path,
                latitude=49.0195,
                longitude=12.0978,
                diocese="Bistum Regensburg",
                deanery="Dekanat Regensburg-Stadt",
                parish="Dompfarrei",
                church_name="Dom St. Peter",
                building_type="Kathedrale",
            )
            self.assertTrue(success)

            meta = self.db.get_metadata(self.img1_path)
            self.assertEqual(meta["latitude"], 49.0195)
            self.assertEqual(meta["longitude"], 12.0978)
            self.assertEqual(meta["diocese"], "Bistum Regensburg")

            # 2. Batch-Georeferenzierung (Frauenkirche München)
            count = self.gazetteer_service.batch_georeference(
                file_paths=[self.img2_path],
                latitude=48.1386,
                longitude=11.5736,
                diocese="Erzbistum München und Freising",
                church_name="Frauenkirche",
                building_type="Kathedrale",
            )
            self.assertEqual(count, 1)

            # 3. Geo-Punkte für Map abrufen
            geo_points = self.gazetteer_service.get_geo_images_for_map()
            self.assertEqual(len(geo_points), 2)

            # 4. Umkreissuche: Im Umkreis von 5 km um Regensburg Zentrum
            reg_results = self.gazetteer_service.search_by_geo_radius(
                latitude=49.0190, longitude=12.0970, radius_km=5.0
            )
            self.assertEqual(len(reg_results), 1)
            self.assertEqual(reg_results[0]["file_path"], self.img1_path)
            self.assertLess(reg_results[0]["distance_km"], 1.0)

            # 5. Umkreissuche: Im Umkreis von 5 km um München Zentrum
            muc_results = self.gazetteer_service.search_by_geo_radius(
                latitude=48.1370, longitude=11.5750, radius_km=5.0
            )
            self.assertEqual(len(muc_results), 1)
            self.assertEqual(muc_results[0]["file_path"], self.img2_path)

            # 6. Facetten zählen
            self.assertEqual(self.db.count_georeferenced_images(), 2)
            self.assertIn("Bistum Regensburg", self.db.get_distinct_dioceses())


if __name__ == "__main__":
    unittest.main()
