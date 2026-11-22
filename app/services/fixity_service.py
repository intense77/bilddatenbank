"""
Fixity-Service & Autonomer Bitrot-Wächter für das Historische Bildarchiv.

Verantwortlich für:
1. Hintergrund-Fixity-Prüfung aller Master-Scans (SHA-256 Bitstream-Preservation).
2. Sofortige Alarmierung bei Bit-Rot, Silent Data Corruption oder fehlenden Dateien.
3. Thread-sicheres Progress-Monitoring für REST-API und Web-UI.
4. Bereitstellung von PREMIS 3.0 Exporten.
"""

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.core.config import settings
from app.services.metadata_db import metadata_db
from app.services.premis_service import premis_service

logger = logging.getLogger("archive_app.fixity_service")


class FixityService:
    def __init__(self):
        self._lock = threading.Lock()
        self._is_running = False
        self._progress = {
            "current": 0,
            "total": 0,
            "current_file": None,
            "status": "idle",
            "percent": 0,
        }
        self._last_result: Optional[Dict[str, Any]] = None
        self._thread: Optional[threading.Thread] = None
        self._scheduler_thread: Optional[threading.Thread] = None
        self._scheduler_stop_event = threading.Event()
        self._scheduler_interval_hours: int = getattr(settings, "FIXITY_AUTO_AUDIT_INTERVAL_HOURS", 24)
        self._scheduler_enabled: bool = getattr(settings, "FIXITY_AUTO_AUDIT_ENABLED", True)

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._is_running

    def get_status(self) -> Dict[str, Any]:
        """Liefert den aktuellen Laufzeit- und Integritätsstatus."""
        with self._lock:
            summary = metadata_db.get_fixity_summary()
            return {
                "is_running": self._is_running,
                "progress": dict(self._progress),
                "summary": summary,
                "last_result": self._last_result,
                "alert_active": summary.get("alert_active", False),
                "scheduler": {
                    "enabled": self._scheduler_enabled,
                    "interval_hours": self._scheduler_interval_hours,
                    "is_active": bool(
                        self._scheduler_enabled
                        and self._scheduler_thread is not None
                        and self._scheduler_thread.is_alive()
                    ),
                    "last_auto_audit": metadata_db.get_system_state("last_auto_fixity_audit"),
                },
            }

    def get_corrupted_items(self) -> List[Dict[str, Any]]:
        """Liefert alle beschädigten oder vermissten Originale."""
        return metadata_db.get_corrupted_metadata()

    def start_verification(
        self,
        folder_path: Optional[str] = None,
        calculate_missing: bool = True,
        background: bool = True,
    ) -> Dict[str, Any]:
        """
        Startet eine Fixity-Integritätsprüfung.
        Wird standardmäßig in einem separaten Hintergrund-Thread ausgeführt,
        damit die Web-App responsiv bleibt.
        """
        with self._lock:
            if self._is_running:
                return {
                    "success": False,
                    "message": "Eine Fixity-Prüfung läuft bereits.",
                    "status": self.get_status(),
                }
            self._is_running = True
            self._progress = {
                "current": 0,
                "total": 0,
                "current_file": "Initialisiere...",
                "status": "running",
                "percent": 0,
            }

        if background:
            self._thread = threading.Thread(
                target=self._run_verification_thread,
                args=(folder_path, calculate_missing),
                daemon=True,
                name="FixityAuditDaemon",
            )
            self._thread.start()
            return {
                "success": True,
                "message": "Fixity-Integritätsprüfung im Hintergrund gestartet.",
                "is_running": True,
            }
        else:
            return self._run_verification_sync(folder_path, calculate_missing)

    def _progress_callback(self, current: int, total: int, file_path: str, status: str) -> None:
        percent = int((current / max(total, 1)) * 100)
        with self._lock:
            self._progress = {
                "current": current,
                "total": total,
                "current_file": Path(file_path).name,
                "status": status,
                "percent": percent,
            }

    def _run_verification_thread(self, folder_path: Optional[str], calculate_missing: bool) -> None:
        try:
            logger.info("Starte Hintergrund-Fixity-Audit (folder=%s)...", folder_path)
            res = metadata_db.verify_fixity(
                folder_path=folder_path,
                calculate_missing=calculate_missing,
                progress_callback=self._progress_callback,
            )
            with self._lock:
                self._last_result = {
                    "completed_at": datetime.now().isoformat(),
                    **res,
                }
                if res.get("corrupted", 0) > 0 or res.get("missing", 0) > 0:
                    logger.warning(
                        "FIXITY ALARM: %d beschädigte, %d fehlende Dateien!",
                        res.get("corrupted", 0),
                        res.get("missing", 0),
                    )
                else:
                    logger.info("Fixity-Audit erfolgreich abgeschlossen. Alle %d Dateien intakt.", res.get("total_checked", 0))
        except Exception as e:
            logger.error("Fehler im Fixity-Audit-Thread: %s", e)
        finally:
            with self._lock:
                self._is_running = False
                self._progress["status"] = "finished"

    def _run_verification_sync(self, folder_path: Optional[str], calculate_missing: bool) -> Dict[str, Any]:
        try:
            res = metadata_db.verify_fixity(
                folder_path=folder_path,
                calculate_missing=calculate_missing,
                progress_callback=self._progress_callback,
            )
            with self._lock:
                self._last_result = {
                    "completed_at": datetime.now().isoformat(),
                    **res,
                }
                self._is_running = False
                self._progress["status"] = "finished"
            return {
                "success": True,
                "result": self._last_result,
            }
        except Exception as e:
            with self._lock:
                self._is_running = False
                self._progress["status"] = "error"
            raise e

    def export_premis_for_path(self, file_path: str) -> bytes:
        """Erzeugt PREMIS-XML für eine einzelne Archivdatei."""
        meta = metadata_db.get_metadata(file_path) or {}
        return premis_service.generate_premis_for_file(file_path=file_path, metadata=meta)

    def export_premis_batch(self, file_paths: List[str]) -> bytes:
        """Erzeugt PREMIS-XML für eine Liste von Archivdateien."""
        items = []
        for p in file_paths:
            m = metadata_db.get_metadata(p) or {}
            m["file_path"] = p
            if "file_name" not in m:
                m["file_name"] = Path(p).name
            items.append(m)
        return premis_service.generate_premis(items=items)

    def start_heartbeat_scheduler(self, interval_hours: Optional[int] = None) -> None:
        """
        Startet den periodischen Hintergrund-Scheduler für automatische Fixity-Audits (Nestor / DIN 31644).
        """
        with self._lock:
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                logger.debug("Fixity-Heartbeat-Scheduler läuft bereits.")
                return

            if interval_hours is not None and interval_hours > 0:
                self._scheduler_interval_hours = interval_hours

            self._scheduler_enabled = True
            self._scheduler_stop_event.clear()
            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop,
                daemon=True,
                name="FixityHeartbeatScheduler",
            )
            self._scheduler_thread.start()
            logger.info(
                "Fixity-Heartbeat-Scheduler gestartet (Intervall: %d Stunden).",
                self._scheduler_interval_hours,
            )

    def stop_heartbeat_scheduler(self) -> None:
        """Stoppt den periodischen Fixity-Scheduler sauber."""
        with self._lock:
            self._scheduler_enabled = False
            if not self._scheduler_thread or not self._scheduler_thread.is_alive():
                return
            self._scheduler_stop_event.set()

        self._scheduler_thread.join(timeout=2.0)
        logger.info("Fixity-Heartbeat-Scheduler beendet.")

    def _scheduler_loop(self) -> None:
        """Periodische Schleife des Hintergrund-Wächters."""
        logger.info("Fixity-Scheduler-Loop aktiv.")
        while not self._scheduler_stop_event.is_set():
            try:
                # Prüfen, wann der letzte Auto-Audit stattfand
                last_audit_str = metadata_db.get_system_state("last_auto_fixity_audit")
                should_run = False
                if not last_audit_str:
                    should_run = True
                else:
                    try:
                        last_dt = datetime.fromisoformat(last_audit_str)
                        elapsed_seconds = (datetime.now() - last_dt).total_seconds()
                        if elapsed_seconds >= (self._scheduler_interval_hours * 3600):
                            should_run = True
                    except Exception:
                        should_run = True

                if should_run and not self.is_running:
                    logger.info("Führe fälligen automatischen Fixity-Heartbeat-Audit aus...")
                    self._run_verification_sync(folder_path=None, calculate_missing=True)
                    metadata_db.set_system_state("last_auto_fixity_audit", datetime.now().isoformat())
                    logger.info("Automatischer Fixity-Heartbeat-Audit abgeschlossen.")

            except Exception as loop_err:
                logger.error("Fehler im Fixity-Scheduler-Loop: %s", loop_err)

            # Warteintervall (prüft jede Minute das Stop-Signal)
            self._scheduler_stop_event.wait(timeout=60.0)


fixity_service = FixityService()
