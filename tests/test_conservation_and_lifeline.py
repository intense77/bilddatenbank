"""
Unittests für Phase 4:
- Konservatorische Zustandsdokumentation & ICOM-Schadenskartierung (Kapitel 17)
- Altersinvariantes Personen-Tracking & Biografischer Zeitstrahl (Kapitel 22)
"""

import unittest
import tempfile
import shutil
from pathlib import Path

from app.services.metadata_db import MetadataDatabase
from app.services.conservation_service import ConservationService
from app.services.lifeline_service import LifelineService, extract_year, determine_life_stage
from app.services.premis_service import premis_service


class TestConservationAndLifeline(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.db_path = Path(self.test_dir) / "test_phase4.db"
        self.db = MetadataDatabase(db_path=str(self.db_path))
        self.conservation = ConservationService(db=self.db)
        self.lifeline = LifelineService(db=self.db)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_damage_annotations_crud(self):
        """Prüft das Erstellen, Auslesen und Löschen von Schadensmarkierungen."""
        file_path = "/archive/scans/1898_regensburg_glasplatte.jpg"
        self.db.upsert_metadata(file_path=file_path, title="Historisches Glasplattennegativ")

        # 1. Annotation anlegen
        dmg = self.conservation.add_damage_annotation(
            file_path=file_path,
            damage_type="silver_mirroring",
            severity="moderate",
            box_x=12.5,
            box_y=20.0,
            box_w=30.0,
            box_h=25.0,
            description="Deutlicher Redox-Spiegeleffekt am oberen Bildrand",
            created_by="archivar_mueller",
            auto_update_level=True,
        )
        self.assertIsNotNone(dmg["id"])
        self.assertEqual(dmg["damage_type"], "silver_mirroring")

        # 2. Auslesen
        damages = self.conservation.get_damages_for_image(file_path)
        self.assertEqual(len(damages), 1)
        self.assertEqual(damages[0]["box_x"], 12.5)

        # 3. Zweite Annotation (kritisch: Glasbruch)
        dmg2 = self.conservation.add_damage_annotation(
            file_path=file_path,
            damage_type="glass_breakage",
            severity="critical",
            box_x=0.0,
            box_y=80.0,
            box_w=40.0,
            box_h=20.0,
            description="Sprung im Trägerglas rechts unten",
            created_by="archivar_mueller",
            auto_update_level=True,
        )

        damages_after = self.conservation.get_damages_for_image(file_path)
        self.assertEqual(len(damages_after), 2)

        # Erhaltungsstufe sollte automatisch auf IV (akut gefährdet) gesetzt worden sein
        meta = self.db.get_metadata(file_path)
        self.assertEqual(meta["preservation_level"], "IV")

        # 4. Löschen
        del_ok = self.conservation.delete_damage_annotation(dmg["id"])
        self.assertTrue(del_ok)
        damages_rem = self.conservation.get_damages_for_image(file_path)
        self.assertEqual(len(damages_rem), 1)
        self.assertEqual(damages_rem[0]["id"], dmg2["id"])

    def test_suggest_preservation_level(self):
        """Prüft die ICOM-Erhaltungsstufen-Klassifikationslogik."""
        # Keine Schäden -> Stufe I
        self.assertEqual(self.conservation.suggest_preservation_level([]), "I")

        # Nur Schmutz / Vergilbung -> Stufe II
        minor_damages = [{"damage_type": "surface_dirt", "severity": "minor"}]
        self.assertEqual(self.conservation.suggest_preservation_level(minor_damages), "II")

        # Silberspiegelung -> Stufe III
        mod_damages = [{"damage_type": "silver_mirroring", "severity": "moderate"}]
        self.assertEqual(self.conservation.suggest_preservation_level(mod_damages), "III")

        # Essigsäure-Syndrom oder Glasbruch -> Stufe IV
        crit_damages = [
            {"damage_type": "fading_yellowing", "severity": "minor"},
            {"damage_type": "vinegar_syndrome", "severity": "critical"},
        ]
        self.assertEqual(self.conservation.suggest_preservation_level(crit_damages), "IV")

    def test_preservation_status_update_and_summary(self):
        """Prüft die explizite Zuweisung von Erhaltungsstufen und die Summary-Aggregation."""
        fp1 = "/archive/pic1.jpg"
        fp2 = "/archive/pic2.jpg"
        self.conservation.set_preservation_status(fp1, preservation_level="III", condition_notes="Aktive Silberspiegelung", carrier_type="gelatin_silver_print")
        self.conservation.set_preservation_status(fp2, preservation_level="IV", condition_notes="Azetatzerfall, Geruchsbildung", carrier_type="cellulose_acetate")

        self.conservation.add_damage_annotation(fp1, damage_type="silver_mirroring", severity="moderate")
        self.conservation.add_damage_annotation(fp2, damage_type="vinegar_syndrome", severity="critical")

        summary = self.conservation.get_conservation_summary()
        self.assertEqual(summary["preservation_levels"]["III"], 1)
        self.assertEqual(summary["preservation_levels"]["IV"], 1)
        self.assertEqual(summary["total_annotated_images"], 2)
        self.assertIn("silver_mirroring", summary["damages_by_type"])
        self.assertIn("vinegar_syndrome", summary["damages_by_type"])

    def test_person_biography_crud(self):
        """Prüft das Speichern und Abrufen biografischer Lebensdaten eines Personen-Clusters."""
        cid = "cluster_bishop_sailer"
        bio = self.lifeline.upsert_biography(
            cluster_id=cid,
            canonical_name="Johann Michael Sailer",
            birth_year=1751,
            death_year=1832,
            ordination_year=1775,
            consecration_year=1822,
            biographical_notes="Bischof von Regensburg, Theologe und Erzieher des Kronprinzen Ludwig.",
            gnd_id="118604929",
        )
        self.assertEqual(bio["canonical_name"], "Johann Michael Sailer")
        self.assertEqual(bio["birth_year"], 1751)

        fetched = self.lifeline.get_biography(cid)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["ordination_year"], 1775)
        self.assertEqual(fetched["consecration_year"], 1822)
        self.assertEqual(fetched["gnd_id"], "118604929")

    def test_cluster_lifeline_timeline(self):
        """Prüft die chronologische Zeitstrahlberechnung und Lebensalters-Ermittlung."""
        cid = "cluster_sailer"
        self.lifeline.upsert_biography(
            cluster_id=cid,
            canonical_name="Johann Michael Sailer",
            birth_year=1751,
            death_year=1832,
            ordination_year=1775,
            consecration_year=1822,
        )

        fp1 = "/archive/sailer_1770_alumnus.jpg"
        fp2 = "/archive/sailer_1825_bischof.jpg"
        fp3 = "/archive/sailer_1795_professor.jpg"
        self.db.upsert_metadata(file_path=fp1, title="Sailer als Seminarist", date="1770")
        self.db.upsert_metadata(file_path=fp2, title="Bischof Sailer im Pontifikalgewand", date="1825")
        self.db.upsert_metadata(file_path=fp3, title="Sailer als Hochschullehrer", date="1795")

        faces = [
            {"face_id": "f2", "file_path": fp2},
            {"face_id": "f1", "file_path": fp1},
            {"face_id": "f3", "file_path": fp3},
        ]

        timeline_data = self.lifeline.build_cluster_timeline(cluster_id=cid, faces=faces)
        self.assertEqual(timeline_data["total_portraits"], 3)
        self.assertEqual(timeline_data["earliest_year"], 1770)
        self.assertEqual(timeline_data["latest_year"], 1825)
        self.assertEqual(timeline_data["timespan_years"], 55)

        # Überprüfe chronologische Reihenfolge: 1770 (Alter 19) -> 1795 (Alter 44) -> 1825 (Alter 74)
        tl = timeline_data["timeline"]
        self.assertEqual(tl[0]["parsed_year"], 1770)
        self.assertEqual(tl[0]["estimated_age"], 19)
        self.assertEqual(tl[0]["life_stage"], "Alumnus / Priesterseminar")

        self.assertEqual(tl[1]["parsed_year"], 1795)
        self.assertEqual(tl[1]["estimated_age"], 44)
        self.assertEqual(tl[1]["life_stage"], "Priester- / Pfarrerjahre")

        self.assertEqual(tl[2]["parsed_year"], 1825)
        self.assertEqual(tl[2]["estimated_age"], 74)
        self.assertEqual(tl[2]["life_stage"], "Bischofsamt / Pontifikat")

    def test_cross_decade_lifeline_suggestions(self):
        """Prüft das automatische Finden von Altersübergängen über Jahrzehnte hinweg."""
        fp_young = "/archive/priester_huber_1932.jpg"
        fp_old = "/archive/weihbischof_huber_1968.jpg"
        self.db.upsert_metadata(file_path=fp_young, title="Neupriester Johann Huber", date="1932")
        self.db.upsert_metadata(file_path=fp_old, title="Weihbischof Dr. Huber Firmreise", date="1968")

        c1 = {
            "id": "c_young",
            "name": "Kaplan Johann Huber",
            "faces": [{"file_path": fp_young}],
        }
        c2 = {
            "id": "c_old",
            "name": "Weihbischof Huber",
            "faces": [{"file_path": fp_old}],
        }

        # Lebensdaten für c1 hinterlegen
        self.lifeline.upsert_biography(cluster_id="c_young", canonical_name="Johann Huber", birth_year=1908, death_year=1980)

        suggestions = self.lifeline.generate_cross_decade_suggestions([c1, c2], min_year_gap=15)
        self.assertEqual(len(suggestions), 1)

        sug = suggestions[0]
        self.assertEqual(sug["earlier_cluster"]["id"], "c_young")
        self.assertEqual(sug["later_cluster"]["id"], "c_old")
        self.assertEqual(sug["year_gap"], 36)
        self.assertGreaterEqual(sug["confidence"], 0.75)
        self.assertTrue(any("Huber" in r for r in sug["reasons"]))

    def test_premis_export_preservation_level(self):
        """Prüft, ob PREMIS 3.0 XML bei vorliegender Erhaltungsstufe den Standard-Tag enthält."""
        file_path = "/archive/glasplatte_altötting.jpg"
        meta = {
            "file_name": "glasplatte_altötting.jpg",
            "file_path": file_path,
            "preservation_level": "IV",
            "condition_notes": "Glasbruch rechts oben, akute Zersetzungsgefahr",
            "sha256": "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
            "sha512": "a" * 128,
            "fixity_status": "OK",
            "last_fixity_check": "2026-11-01T12:00:00",
        }
        xml_bytes = premis_service.generate_premis_for_file(file_path=file_path, metadata=meta)
        xml_str = xml_bytes.decode("utf-8")

        self.assertIn("<premis:preservationLevel>", xml_str)
        self.assertIn("Stufe IV", xml_str)
    def test_cluster_revision_tracking(self):
        """Prüft Revisionsdaten (labeled_at, labeled_by, previous_labels, curation_status) bei Clustern."""
        cid = "cluster_rev_test"
        # 1. Erste Zuweisung
        c1 = self.db.upsert_cluster(
            cluster_id=cid,
            name="Kaplan Josef",
            labeled_at="2026-11-01T10:00:00",
            labeled_by="archivar_schmidt",
            previous_labels=[],
            curation_status="VERIFIED",
        )
        self.assertEqual(c1["name"], "Kaplan Josef")
        self.assertEqual(c1["labeled_by"], "archivar_schmidt")
        self.assertEqual(c1["curation_status"], "VERIFIED")

        # 2. Zweite Zuweisung / Umbenennung
        c2 = self.db.upsert_cluster(
            cluster_id=cid,
            name="Stadtpfarrer Josef Meier",
            labeled_at="2026-11-01T11:00:00",
            labeled_by="konservator_weber",
            previous_labels=["Kaplan Josef"],
            curation_status="VERIFIED",
        )
        self.assertEqual(c2["name"], "Stadtpfarrer Josef Meier")
        self.assertEqual(c2["labeled_by"], "konservator_weber")

        fetched = self.db.get_cluster(cid)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["name"], "Stadtpfarrer Josef Meier")
        self.assertEqual(fetched["labeled_by"], "konservator_weber")
        self.assertIn("Kaplan Josef", fetched["previous_labels"])
        self.assertEqual(fetched["curation_status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
