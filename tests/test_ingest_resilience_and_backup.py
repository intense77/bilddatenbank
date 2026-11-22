"""
Unit- und Integrationstests für Phase 2:
1. Meilenstein 2.1: Ingest-Resilienz, Fehlerprotokollierung (failed_files.jsonl & ingest_errors Tabelle)
2. Meilenstein 2.2: Automatisierte Online-Snapshots (PRAGMA vacuum_into) & Backup-Rotation
"""

import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from pathlib import Path
from PIL import Image

from app.services.metadata_db import MetadataDatabase
from app.services.ingest_error_service import log_failed_file
from app.services.backup_service import BackupService


class TestIngestResilienceAndBackup(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_resilience.db"
        self.db = MetadataDatabase(db_path=self.db_path)

        # BackupService mit eigenem Testordner
        self.backup_dir = Path(self.temp_dir.name) / "backups"
        self.backup_service = BackupService(base_backup_dir=self.backup_dir)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_log_and_query_ingest_errors(self):
        """Testet das Protokollieren, Abfragen und Zählen von Ingest-Fehlern in SQLite."""
        err1_id = self.db.log_ingest_error(
            file_path="/archive/scans/glasplatte_001.jpg",
            file_name="glasplatte_001.jpg",
            error_type="CorruptImage",
            error_message="JPEG marker truncated / SOS segment missing",
            import_id="imp_123",
        )
        self.assertGreater(err1_id, 0)

        err2_id = self.db.log_ingest_error(
            file_path="/archive/scans/diapositiv_002.tif",
            file_name="diapositiv_002.tif",
            error_type="PermissionDenied",
            error_message="Permission denied (OS error 13)",
            import_id="imp_123",
        )
        self.assertGreater(err2_id, 0)

        # Prüfe Zähler
        self.assertEqual(self.db.count_ingest_errors(unresolved_only=True), 2)
        self.assertEqual(self.db.count_ingest_errors(unresolved_only=False), 2)

        # Abfrage aller ungelösten Fehler
        errors = self.db.get_ingest_errors(unresolved_only=True)
        self.assertEqual(len(errors), 2)
        self.assertEqual(errors[0]["file_name"], "diapositiv_002.tif")  # neuester zuerst
        self.assertEqual(errors[0]["error_type"], "PermissionDenied")

        # Fehler 1 als gelöst markieren
        resolved = self.db.resolve_ingest_error(err1_id)
        self.assertTrue(resolved)

        self.assertEqual(self.db.count_ingest_errors(unresolved_only=True), 1)
        self.assertEqual(self.db.count_ingest_errors(unresolved_only=False), 2)

        # Gelöste aufräumen
        cleared = self.db.clear_resolved_ingest_errors()
        self.assertEqual(cleared, 1)
        self.assertEqual(self.db.count_ingest_errors(unresolved_only=False), 1)

    def test_log_failed_file_classification(self):
        """Testet die automatische Klassifikation von Ausnahmen und das JSONL-Log."""
        dummy_file = Path(self.temp_dir.name) / "test_corrupt.jpg"
        dummy_file.write_bytes(b"NOT_A_VALID_IMAGE_HEADER")

        with patch("app.services.metadata_db.metadata_db", self.db):
            # 1. PermissionError
            log_failed_file(dummy_file, PermissionError("Access denied"), import_id="test_run")
            # 2. Corrupt / OSError
            log_failed_file(dummy_file, OSError("broken data stream when reading image file"), import_id="test_run")

        errors = self.db.get_ingest_errors(unresolved_only=True)
        self.assertEqual(len(errors), 2)
        types = [e["error_type"] for e in errors]
        self.assertIn("PermissionDenied", types)
        self.assertIn("CorruptImage", types)

        # Prüfe, dass data/logs/failed_files.jsonl geschrieben wurde
        jsonl_path = Path("data/logs/failed_files.jsonl")
        self.assertTrue(jsonl_path.exists())
        lines = jsonl_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertGreaterEqual(len(lines), 2)
        last_entry = json.loads(lines[-1])
        self.assertEqual(last_entry["file_name"], "test_corrupt.jpg")
        self.assertIn("error_type", last_entry)

    def test_backup_service_sqlite_vacuum_into(self):
        """Testet die atomare Sicherung via PRAGMA vacuum_into und Datenintegrität."""
        # Testdaten in SQLite schreiben
        self.db.upsert_metadata(
            file_path="/data/photos/test_bild.jpg",
            file_name="test_bild.jpg",
            signature="SIG-1925",
            title="Sicherungstest Bild",
            date="1925",
        )

        # Mock metadata_db im BackupService mit unserer Test-DB
        with patch("app.services.metadata_db.metadata_db", self.db):
            result = self.backup_service.create_backup(operator="test_suite")

        self.assertTrue(result["success"])
        self.assertIsNotNone(result["sqlite"])
        self.assertTrue(result["sqlite"]["success"])
        self.assertGreater(result["sqlite"]["size_bytes"], 0)

        backup_file = Path(result["sqlite"]["file_path"])
        self.assertTrue(backup_file.exists())

        # Snapshot als eigenständige SQLite-DB öffnen und verifizieren
        snap_conn = sqlite3.connect(backup_file)
        cur = snap_conn.cursor()
        cur.execute("SELECT title, signature FROM metadata WHERE file_path = '/data/photos/test_bild.jpg'")
        row = cur.fetchone()
        snap_conn.close()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], "Sicherungstest Bild")
        self.assertEqual(row[1], "SIG-1925")

    def test_backup_rotation_policy(self):
        """Testet die automatische Rotationsrichtlinie (7 Tage täglich, 4 Wochen wöchentlich)."""
        now = datetime.now(timezone.utc)

        # 1. Sehr altes Backup vor 45 Tagen (muss gelöscht werden)
        old_dt = now - timedelta(days=45)
        old_file = self.backup_service.sqlite_dir / f"metadata_backup_{old_dt.strftime('%Y%m%d_%H%M%S')}.db"
        old_file.write_text("old_backup")

        # 2. Zwei Backups in derselben Kalenderwoche vor 14 Tagen (nur 1 darf bleiben)
        w2_dt1 = now.replace(hour=10, minute=0, second=0, microsecond=0) - timedelta(days=14)
        w2_file1 = self.backup_service.sqlite_dir / f"metadata_backup_{w2_dt1.strftime('%Y%m%d_%H%M%S')}.db"
        w2_file1.write_text("w2_backup_1")

        w2_dt2 = w2_dt1 + timedelta(hours=2)
        w2_file2 = self.backup_service.sqlite_dir / f"metadata_backup_{w2_dt2.strftime('%Y%m%d_%H%M%S')}.db"
        w2_file2.write_text("w2_backup_2")

        # 3. Frisches Backup von heute (muss bleiben)
        today_file = self.backup_service.sqlite_dir / f"metadata_backup_{now.strftime('%Y%m%d_%H%M%S')}.db"
        today_file.write_text("today_backup")

        removed = self.backup_service.rotate_backups(keep_days=7, keep_weeks=4)
        self.assertEqual(removed, 2)  # das 45-Tage-alte und das redundante Wochenbackup

        self.assertFalse(old_file.exists())
        self.assertTrue(today_file.exists())
        # Von den beiden vor 14 Tagen darf nur genau 1 übrig sein
        remaining_w2 = [f for f in [w2_file1, w2_file2] if f.exists()]
        self.assertEqual(len(remaining_w2), 1)

    def test_list_backups_and_stats(self):
        """Testet die Abfrage von Backup-Listen und Statistiken."""
        # 2 Backups erzeugen
        f1 = self.backup_service.sqlite_dir / "metadata_backup_20261101_100000.db"
        f1.write_bytes(b"0" * 2048)
        f2 = self.backup_service.sqlite_dir / "metadata_backup_20261101_120000.db"
        f2.write_bytes(b"0" * 4096)

        backups = self.backup_service.list_backups()
        self.assertEqual(len(backups), 2)
        self.assertEqual(backups[0]["filename"], "metadata_backup_20261101_120000.db")

        stats = self.backup_service.get_backup_stats()
        self.assertEqual(stats["total_backups"], 2)
        self.assertEqual(stats["total_size_bytes"], 6144)
        self.assertIn("KB", stats["total_size_human"])

    def test_sqlite_connection_closes_on_context_exit(self):
        """Prüft, dass _get_connection() die SQLite-Verbindung beim Verlassen des with-Blocks schließt."""
        with self.db._get_connection() as conn:
            row = conn.execute("SELECT 1").fetchone()
            self.assertEqual(row[0], 1)

        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")

    def test_qdrant_snapshot_download_rotation_and_scheduler(self):
        """Prüft Qdrant-Snapshot-Download (gemockt), Snapshot-Rotation und Backup-Scheduler."""
        import io
        from types import SimpleNamespace

        fake_snap_bytes = b"QDRANT_FAKE_SNAPSHOT_ARCHIVE"
        fake_resp = io.BytesIO(fake_snap_bytes)

        class _FakeHTTPResp:
            def __init__(self, bio):
                self._bio = bio
            def read(self, n=-1):
                return self._bio.read(n)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        fake_qdrant = SimpleNamespace(
            check_health=lambda: True,
            client=SimpleNamespace(
                create_snapshot=lambda collection_name: SimpleNamespace(
                    name=f"{collection_name}-20261115.snapshot",
                    size=len(fake_snap_bytes),
                    creation_time="2026-11-15T12:00:00Z",
                )
            ),
        )

        with patch("app.services.metadata_db.metadata_db", self.db), \
             patch("app.services.qdrant_service.QdrantService", return_value=fake_qdrant), \
             patch("urllib.request.urlopen", side_effect=[_FakeHTTPResp(io.BytesIO(fake_snap_bytes)), _FakeHTTPResp(io.BytesIO(fake_snap_bytes))]):
            result = self.backup_service.create_backup(operator="test_qdrant")

        self.assertTrue(result["success"])
        self.assertTrue(result["qdrant"]["success"])
        for col_info in result["qdrant"]["collections"].values():
            self.assertTrue(col_info["downloaded"])
            self.assertTrue(Path(col_info["file_path"]).is_file())

        # Älteren .snapshot (>35 Tage) anlegen und Rotation prüfen
        old_dt = datetime.now(timezone.utc) - timedelta(days=45)
        old_snap = self.backup_service.qdrant_dir / f"{old_dt.strftime('%Y%m%d_%H%M%S')}_archive_images.snapshot"
        old_snap.write_bytes(b"old")
        removed = self.backup_service.rotate_backups(keep_days=7, keep_weeks=4)
        self.assertGreaterEqual(removed, 1)
        self.assertFalse(old_snap.exists())

        # Scheduler starten & sauber stoppen
        self.backup_service.start_scheduler(interval_hours=24)
        self.assertIsNotNone(self.backup_service._scheduler_thread)
        self.assertTrue(self.backup_service._scheduler_thread.is_alive())
        self.backup_service.stop_scheduler()
        self.assertFalse(self.backup_service._scheduler_thread.is_alive())

    def test_backup_disk_space_guard_and_db_maintenance(self):
        """Prüft Speicherplatz-Schutz vor Backups sowie Session-/WAL-Wartung."""
        with patch.object(self.backup_service, "check_disk_space", return_value={
            "path": str(self.backup_dir),
            "free_mb": 10.0,
            "total_mb": 1000.0,
            "usage_percent": 99.0,
            "min_free_mb": 512,
            "sufficient": False,
            "low_disk_space": True,
        }):
            res = self.backup_service.create_backup(operator="test_low_disk")
        self.assertFalse(res["success"])
        self.assertIn("Zu wenig freier Speicherplatz", res["sqlite"]["error"])

        maint = self.db.run_maintenance()
        self.assertTrue(maint["wal_checkpointed"])
        self.assertGreaterEqual(maint["cleaned_sessions"], 0)

    def test_sqlite_and_qdrant_restore_workflow(self):
        """Prüft SQLite-Restore (inkl. pre_restore-Sicherung) und Qdrant-Snapshot-Upload-Restore."""
        import io
        from unittest.mock import MagicMock

        # 1. SQLite-Backup erzeugen
        self.db.upsert_metadata(
            file_path="/data/photos/restore_test.jpg",
            file_name="restore_test.jpg",
            signature="RESTORE-1",
            title="Vor Backup",
            date="1930",
        )
        with patch("app.services.metadata_db.metadata_db", self.db):
            created = self.backup_service.create_backup(operator="test_restore")
        self.assertTrue(created["success"])
        backup_filename = created["sqlite"]["file_name"]

        # Datenbank nach dem Backup verändern
        self.db.upsert_metadata(
            file_path="/data/photos/restore_test.jpg",
            file_name="restore_test.jpg",
            signature="RESTORE-1",
            title="Ueberschrieben",
            date="1930",
        )
        self.assertEqual(self.db.get_metadata("/data/photos/restore_test.jpg")["title"], "Ueberschrieben")

        # Restore ausführen -> alter Titel muss wiederhergestellt sein
        with patch("app.services.metadata_db.metadata_db", self.db):
            restored = self.backup_service.restore_sqlite_backup(backup_filename, operator="test_admin")
        self.assertEqual(restored["status"], "restored")
        self.assertIsNotNone(restored["pre_restore_backup"])
        self.assertEqual(self.db.get_metadata("/data/photos/restore_test.jpg")["title"], "Vor Backup")

        # 2. Qdrant-Snapshot-Restore (HTTP POST gemockt)
        snap_file = self.backup_service.qdrant_dir / "20261121_120000_archive_images.snapshot"
        snap_file.write_bytes(b"SNAP_ARCHIVE_BYTES")
        fake_resp = MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False
        fake_resp.read.return_value = b'{"result": true}'

        with patch("app.services.metadata_db.metadata_db", self.db), \
             patch("urllib.request.urlopen", return_value=fake_resp) as mock_urlopen:
            q_res = self.backup_service.restore_qdrant_snapshot(snap_file.name, operator="test_admin")

        self.assertEqual(q_res["status"], "restored")
        self.assertEqual(q_res["collection_name"], "archive_images")
        mock_urlopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
