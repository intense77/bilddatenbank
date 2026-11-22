"""
Automatisierter Backup- & Online-Snapshot-Dienst (Kapitel 29).
Erstellt atomare SQLite WAL-Sicherungen (PRAGMA vacuum_into) und Qdrant-Snapshots
inklusive automatischer Rotationsrichtlinie (7 Tages-Backups, 4 Wochen-Backups).
"""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


class BackupService:
    def __init__(self, base_backup_dir: Optional[Path] = None):
        self.backup_dir = base_backup_dir or Path("data/backups")
        self.sqlite_dir = self.backup_dir / "sqlite"
        self.qdrant_dir = self.backup_dir / "qdrant"
        self._lock = threading.Lock()
        self._scheduler_thread: Optional[threading.Thread] = None
        self._scheduler_stop_event = threading.Event()
        self._scheduler_interval_hours: int = 24
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        self.sqlite_dir.mkdir(parents=True, exist_ok=True)
        self.qdrant_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        for unit in ["B", "KB", "MB", "GB"]:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.1f} TB"

    def _download_qdrant_snapshot(
        self,
        col_name: str,
        snap_name: str,
        target_path: Path,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        """Lädt einen erzeugten Qdrant-Collection-Snapshot per HTTP-REST lokal herunter."""
        scheme = "https" if settings.QDRANT_HTTPS else "http"
        col_q = urllib.parse.quote(col_name, safe="")
        snap_q = urllib.parse.quote(snap_name, safe="")
        url = f"{scheme}://{settings.QDRANT_HOST}:{settings.QDRANT_PORT}/collections/{col_q}/snapshots/{snap_q}"

        headers = {}
        if settings.QDRANT_API_KEY:
            headers["api-key"] = settings.QDRANT_API_KEY

        req = urllib.request.Request(url, headers=headers, method="GET")
        sha256 = hashlib.sha256()
        total_bytes = 0
        tmp_path = target_path.with_suffix(target_path.suffix + ".part")

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp_path, "wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    sha256.update(chunk)
                    total_bytes += len(chunk)
            tmp_path.replace(target_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

        return {
            "local_file": target_path.name,
            "file_path": str(target_path),
            "size_bytes": total_bytes,
            "size_human": self._format_size(total_bytes),
            "sha256": sha256.hexdigest(),
            "downloaded": True,
        }

    @staticmethod
    def check_disk_space(target_path: Optional[Path] = None, min_free_mb: Optional[int] = None) -> Dict[str, Any]:
        """Prüft den freien Festplattenplatz am Zielpfad."""
        probe = (target_path or Path(".")).resolve()
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        usage = shutil.disk_usage(probe)
        free_mb = round(usage.free / (1024 * 1024), 2)
        total_mb = round(usage.total / (1024 * 1024), 2)
        used_pct = round(((usage.total - usage.free) / usage.total) * 100, 1) if usage.total > 0 else 0.0
        required_mb = min_free_mb if min_free_mb is not None else getattr(settings, "MIN_FREE_DISK_MB", 512)
        return {
            "path": str(probe),
            "free_mb": free_mb,
            "total_mb": total_mb,
            "usage_percent": used_pct,
            "min_free_mb": required_mb,
            "sufficient": free_mb >= required_mb,
            "low_disk_space": free_mb < required_mb,
        }

    @staticmethod
    def verify_sqlite_backup(db_path: Path) -> bool:
        """Prüft die strukturelle Integrität einer gesicherten SQLite-Datei mittels PRAGMA integrity_check."""
        conn = sqlite3.connect(str(db_path), timeout=10.0)
        try:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            return bool(row and str(row[0]).lower() == "ok")
        finally:
            conn.close()

    def create_backup(self, operator: str = "local_archivist") -> Dict[str, Any]:
        """
        Führt ein vollständiges Online-Backup durch:
        1. Atomare, nicht-blockierende SQLite-Sicherung via 'PRAGMA vacuum_into'
        2. Qdrant-Vektordatenbank Collection-Snapshots
        3. Automatische Backup-Rotation (7 Tage täglich, 4 Wochen wöchentlich)
        4. Revisionssichere Protokollierung im KDG Audit-Log
        """
        from app.services.metadata_db import metadata_db

        now = datetime.now(timezone.utc)
        timestamp_str = now.strftime("%Y%m%d_%H%M%S")
        backup_id = f"backup_{timestamp_str}"

        results: Dict[str, Any] = {
            "backup_id": backup_id,
            "timestamp": now.isoformat(),
            "operator": operator,
            "sqlite": None,
            "qdrant": None,
            "rotation_removed_count": 0,
            "success": False,
        }

        disk_info = self.check_disk_space(self.backup_dir)
        results["disk"] = disk_info
        if not disk_info["sufficient"]:
            err_msg = f"Zu wenig freier Speicherplatz für Backup ({disk_info['free_mb']} MB frei, benötigt >= {disk_info['min_free_mb']} MB)."
            logger.error(err_msg)
            results["sqlite"] = {"success": False, "error": err_msg}
            return results

        # 1. SQLite atomar sichern
        target_db_file = self.sqlite_dir / f"metadata_backup_{timestamp_str}.db"
        try:
            with metadata_db._get_connection() as conn:
                # VACUUM INTO erzeugt im WAL-Betrieb einen atomaren, konsistenten Snapshot
                conn.execute(f"VACUUM INTO '{target_db_file.resolve()}';")

            if target_db_file.exists():
                size_bytes = target_db_file.stat().st_size
                integrity_ok = self.verify_sqlite_backup(target_db_file)
                # SHA-256 Prüfsumme ermitteln
                sha256 = hashlib.sha256()
                with open(target_db_file, "rb") as f:
                    while chunk := f.read(65536):
                        sha256.update(chunk)
                checksum = sha256.hexdigest()

                results["sqlite"] = {
                    "file_name": target_db_file.name,
                    "file_path": str(target_db_file),
                    "size_bytes": size_bytes,
                    "size_human": self._format_size(size_bytes),
                    "sha256": checksum,
                    "integrity_ok": integrity_ok,
                    "success": integrity_ok,
                }
                if not integrity_ok:
                    results["sqlite"]["error"] = "PRAGMA integrity_check fehlgeschlagen."
                logger.info("SQLite-Online-Backup erfolgreich erstellt: %s (%s)", target_db_file.name, results["sqlite"]["size_human"])
            else:
                results["sqlite"] = {"success": False, "error": "Zieldatei wurde nicht erzeugt."}
        except Exception as sq_err:
            logger.error("Fehler bei SQLite-Sicherung: %s", sq_err)
            results["sqlite"] = {"success": False, "error": str(sq_err)}

        # 2. Qdrant Snapshot erstellen
        try:
            from app.services.qdrant_service import QdrantService
            qs = QdrantService()
            qdrant_snapshots = {}

            if qs.check_health():
                for col_name in [settings.COLLECTION_IMAGES, settings.COLLECTION_FACES]:
                    try:
                        snap = qs.client.create_snapshot(collection_name=col_name)
                        snap_name = getattr(snap, "name", str(snap))
                        col_info: Dict[str, Any] = {
                            "name": snap_name,
                            "size": getattr(snap, "size", 0),
                            "created_at": getattr(snap, "creation_time", timestamp_str),
                            "downloaded": False,
                        }
                        if snap_name:
                            target_snap = self.qdrant_dir / f"{timestamp_str}_{col_name}.snapshot"
                            try:
                                dl_info = self._download_qdrant_snapshot(col_name, snap_name, target_snap)
                                col_info.update(dl_info)
                            except Exception as dl_err:
                                logger.warning("Download des Qdrant-Snapshots %s/%s fehlgeschlagen: %s", col_name, snap_name, dl_err)
                                col_info["download_error"] = str(dl_err)
                        qdrant_snapshots[col_name] = col_info
                    except Exception as col_err:
                        logger.warning("Qdrant-Snapshot für %s fehlgeschlagen: %s", col_name, col_err)
                        qdrant_snapshots[col_name] = {"error": str(col_err)}

                # Metadaten über Qdrant-Snapshots ablegen
                qdrant_meta_file = self.qdrant_dir / f"qdrant_snapshot_{timestamp_str}.json"
                with open(qdrant_meta_file, "w", encoding="utf-8") as f:
                    json.dump(qdrant_snapshots, f, indent=2, ensure_ascii=False)

                results["qdrant"] = {
                    "meta_file": qdrant_meta_file.name,
                    "collections": qdrant_snapshots,
                    "success": True,
                }
            else:
                results["qdrant"] = {"success": False, "message": "Qdrant derzeit nicht erreichbar; SQLite gesichert."}
        except Exception as qd_err:
            logger.warning("Qdrant Snapshot übersprungen: %s", qd_err)
            results["qdrant"] = {"success": False, "error": str(qd_err)}

        # Gesamterfolg: SQLite muss mindestens erfolgreich sein
        results["success"] = bool(results["sqlite"] and results["sqlite"].get("success"))

        # 3. Rotationsrichtlinie anwenden
        removed = self.rotate_backups(keep_days=7, keep_weeks=4)
        results["rotation_removed_count"] = removed

        # 4. KDG Audit-Log
        try:
            metadata_db.add_audit_log(
                action="BACKUP_CREATED",
                target_type="SYSTEM_BACKUP",
                target_id=backup_id,
                details=results,
                operator=operator,
            )
        except Exception as aud_err:
            logger.debug("Audit-Log für Backup fehlgeschlagen: %s", aud_err)

        return results

    def rotate_backups(self, keep_days: int = 7, keep_weeks: int = 4) -> int:
        """
        Rotationsrichtlinie:
        - Alle Backups der letzten `keep_days` (z. B. 7) Tage behalten.
        - Ältere Backups: 1 Snapshot pro Woche für die letzten `keep_weeks` (z. B. 4) Wochen.
        - Ältere Backups jenseits des Fensters werden gelöscht.
        """
        removed_count = 0
        now = datetime.now(timezone.utc)
        daily_threshold = now - timedelta(days=keep_days)
        max_retention_threshold = now - timedelta(days=keep_days + (keep_weeks * 7))

        db_files = sorted(self.sqlite_dir.glob("metadata_backup_*.db"))
        # Datums-Parsing
        file_entries = []
        for f in db_files:
            try:
                # Name: metadata_backup_YYYYMMDD_HHMMSS.db
                parts = f.stem.replace("metadata_backup_", "").split("_")
                dt = datetime.strptime(f"{parts[0]}_{parts[1]}", "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)
                file_entries.append((dt, f))
            except Exception:
                continue

        # Wöchentlich aggregieren für den Bereich zwischen daily_threshold und max_retention_threshold
        seen_weeks = set()
        for dt, path in sorted(file_entries, reverse=True):
            if dt >= daily_threshold:
                # Innerhalb der letzten 7 Tage -> behalten
                continue
            elif dt >= max_retention_threshold:
                # Innerhalb von 4 Wochen: pro Kalenderwoche nur die neueste behalten
                week_key = (dt.year, dt.isocalendar()[1])
                if week_key not in seen_weeks:
                    seen_weeks.add(week_key)
                else:
                    try:
                        path.unlink()
                        removed_count += 1
                        logger.info("Backup-Rotation: Altes Tages-Backup entfernt: %s", path.name)
                    except Exception as e:
                        logger.warning("Konnte altes Backup nicht löschen: %s (%s)", path, e)
            else:
                # Älter als 4 Wochen -> löschen
                try:
                    path.unlink()
                    removed_count += 1
                    logger.info("Backup-Rotation: Abgelaufenes Backup entfernt: %s", path.name)
                except Exception as e:
                    logger.warning("Konnte altes Backup nicht löschen: %s (%s)", path, e)

        # Entsprechende Qdrant-Metadateien und lokale .snapshot-Archive nach gleicher Retention aufräumen
        q_files = sorted(list(self.qdrant_dir.glob("qdrant_snapshot_*.json")) + list(self.qdrant_dir.glob("*.snapshot")))
        for qf in q_files:
            try:
                stem = qf.stem.replace("qdrant_snapshot_", "")
                parts = stem.split("_")
                dt = datetime.strptime(f"{parts[0]}_{parts[1]}", "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)
                if dt < max_retention_threshold:
                    qf.unlink()
                    if qf.suffix == ".snapshot":
                        removed_count += 1
            except Exception:
                pass

        return removed_count

    def list_backups(self) -> List[Dict[str, Any]]:
        """Listet alle vorhandenen SQLite-Backups mit Metadaten auf."""
        items: List[Dict[str, Any]] = []
        for f in sorted(self.sqlite_dir.glob("metadata_backup_*.db"), reverse=True):
            try:
                stat = f.stat()
                created = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                items.append({
                    "id": f.stem,
                    "filename": f.name,
                    "file_path": str(f),
                    "size_bytes": stat.st_size,
                    "size_human": self._format_size(stat.st_size),
                    "created_at": created,
                    "type": "sqlite_wal_snapshot",
                })
            except Exception:
                continue
        return items

    def get_backup_stats(self) -> Dict[str, Any]:
        """Gibt Gesamtzahl, aggregierten Speicherbedarf und Zeitstempel des letzten Backups zurück."""
        backups = self.list_backups()
        total_bytes = sum(b["size_bytes"] for b in backups)
        last_backup = backups[0]["created_at"] if backups else None

        qdrant_snaps = list(self.qdrant_dir.glob("*.snapshot"))
        qdrant_bytes = sum(f.stat().st_size for f in qdrant_snaps if f.exists())

        return {
            "total_backups": len(backups),
            "total_size_bytes": total_bytes,
            "total_size_human": self._format_size(total_bytes),
            "qdrant_snapshot_count": len(qdrant_snaps),
            "qdrant_snapshot_size_bytes": qdrant_bytes,
            "qdrant_snapshot_size_human": self._format_size(qdrant_bytes),
            "last_backup_at": last_backup,
            "backup_dir": str(self.backup_dir.resolve()),
            "sqlite_dir": str(self.sqlite_dir.resolve()),
            "qdrant_dir": str(self.qdrant_dir.resolve()),
        }

    def list_qdrant_backups(self) -> List[Dict[str, Any]]:
        """Listet alle lokal gespeicherten Qdrant-Snapshot-Archive auf."""
        items: List[Dict[str, Any]] = []
        for f in sorted(self.qdrant_dir.glob("*.snapshot"), reverse=True):
            try:
                stat = f.stat()
                created = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                parts = f.stem.split("_", 2)
                col_name = parts[2] if len(parts) >= 3 else "unknown"
                items.append({
                    "id": f.stem,
                    "filename": f.name,
                    "collection_name": col_name,
                    "file_path": str(f),
                    "size_bytes": stat.st_size,
                    "size_human": self._format_size(stat.st_size),
                    "created_at": created,
                    "type": "qdrant_snapshot",
                })
            except Exception:
                continue
        return items

    def restore_sqlite_backup(self, filename: str, operator: str = "local_admin") -> Dict[str, Any]:
        """
        Stellt eine SQLite-Datenbank aus einem verifizierten Backup wieder her.
        Erstellt vorab automatisch eine Sicherheitskopie des aktuellen Bestands.
        """
        from app.services.metadata_db import metadata_db

        safe_name = Path(filename).name
        if not safe_name or safe_name != filename:
            raise ValueError("Ungültiger Backup-Dateiname.")

        backup_file = (self.sqlite_dir / safe_name).resolve()
        if backup_file.parent != self.sqlite_dir.resolve() or not backup_file.is_file():
            raise FileNotFoundError(f"SQLite-Backup '{safe_name}' nicht gefunden.")

        if not self.verify_sqlite_backup(backup_file):
            raise ValueError(f"Integritätsprüfung für '{safe_name}' fehlgeschlagen.")

        target_db = Path(metadata_db.db_path).resolve()
        pre_restore_path: Optional[Path] = None
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        if target_db.is_file():
            pre_restore_path = self.sqlite_dir / f"pre_restore_{ts}.db"
            with metadata_db._get_connection() as cur_conn:
                cur_conn.execute(f"VACUUM INTO '{pre_restore_path.resolve()}';")

        src_conn = sqlite3.connect(str(backup_file), timeout=15.0)
        dst_conn = sqlite3.connect(str(target_db), timeout=15.0)
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            src_conn.close()
            dst_conn.close()

        result = {
            "status": "restored",
            "backup_type": "sqlite",
            "restored_from": safe_name,
            "target_db": str(target_db),
            "pre_restore_backup": pre_restore_path.name if pre_restore_path else None,
            "operator": operator,
            "restored_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            metadata_db.add_audit_log(
                action="BACKUP_RESTORED",
                target_type="SYSTEM_BACKUP",
                target_id=safe_name,
                details=result,
                operator=operator,
            )
        except Exception:
            pass
        return result

    def restore_qdrant_snapshot(
        self,
        filename: str,
        collection_name: Optional[str] = None,
        operator: str = "local_admin",
        timeout: float = 120.0,
    ) -> Dict[str, Any]:
        """Stellt einen lokalen Qdrant-Collection-Snapshot per HTTP-REST-Upload wieder her."""
        import uuid
        from app.services.metadata_db import metadata_db

        safe_name = Path(filename).name
        if not safe_name or safe_name != filename:
            raise ValueError("Ungültiger Snapshot-Dateiname.")

        snap_file = (self.qdrant_dir / safe_name).resolve()
        if snap_file.parent != self.qdrant_dir.resolve() or not snap_file.is_file():
            raise FileNotFoundError(f"Qdrant-Snapshot '{safe_name}' nicht gefunden.")

        col = collection_name
        if not col:
            parts = snap_file.stem.split("_", 2)
            col = parts[2] if len(parts) >= 3 else ""
        if not col:
            raise ValueError("Collection-Name konnte nicht ermittelt werden.")

        scheme = "https" if settings.QDRANT_HTTPS else "http"
        col_q = urllib.parse.quote(col, safe="")
        url = f"{scheme}://{settings.QDRANT_HOST}:{settings.QDRANT_PORT}/collections/{col_q}/snapshots/upload"

        boundary = f"----ArchiveSnapshotBoundary{uuid.uuid4().hex}"
        payload_bytes = snap_file.read_bytes()
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="snapshot"; filename="{safe_name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8") + payload_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        if settings.QDRANT_API_KEY:
            headers["api-key"] = settings.QDRANT_API_KEY

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_body = resp.read().decode("utf-8", errors="replace")

        result = {
            "status": "restored",
            "backup_type": "qdrant",
            "collection_name": col,
            "restored_from": safe_name,
            "qdrant_response": resp_body,
            "operator": operator,
            "restored_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            metadata_db.add_audit_log(
                action="QDRANT_SNAPSHOT_RESTORED",
                target_type="SYSTEM_BACKUP",
                target_id=safe_name,
                details=result,
                operator=operator,
            )
        except Exception:
            pass
        return result

    def start_scheduler(self, interval_hours: Optional[int] = None) -> None:
        """Startet den periodischen Hintergrund-Scheduler für automatische Online-Backups."""
        with self._lock:
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                return
            if interval_hours is not None and interval_hours > 0:
                self._scheduler_interval_hours = interval_hours
            self._scheduler_stop_event.clear()
            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop,
                daemon=True,
                name="BackupScheduler",
            )
            self._scheduler_thread.start()
            logger.info("Automatischer Backup-Scheduler gestartet (Intervall: %dh).", self._scheduler_interval_hours)

    def stop_scheduler(self) -> None:
        """Beendet den Hintergrund-Scheduler sauber."""
        self._scheduler_stop_event.set()
        if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
            self._scheduler_thread.join(timeout=2.0)

    def _scheduler_loop(self) -> None:
        interval_sec = max(60, self._scheduler_interval_hours * 3600)
        while not self._scheduler_stop_event.wait(timeout=interval_sec):
            try:
                self.create_backup(operator="auto_scheduler")
            except Exception as exc:
                logger.error("Fehler im automatischen Backup-Scheduler: %s", exc)


backup_service = BackupService()


if __name__ == "__main__":
    import sys
    print("Starte manuelles Archiv-Backup...")
    svc = BackupService()
    res = svc.create_backup(operator="cli")
    print(json.dumps(res, indent=2))
    sys.exit(0 if res.get("success") else 1)
