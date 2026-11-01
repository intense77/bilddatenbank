"""
Strukturiertes Reject- & Fehlerprotokollierungs-Modul (Kapitel 12).
Erfasst beschädigte, unlesbare oder geschützte Archivalien in failed_files.jsonl und SQLite.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def log_failed_file(
    file_path: Path,
    error: Exception,
    import_id: Optional[str] = None,
) -> None:
    """Schreibt Verarbeitungsfehler strukturiert in data/logs/failed_files.jsonl und in die SQLite-Tabelle ingest_errors."""
    err_cls = error.__class__.__name__
    err_msg = str(error)

    if isinstance(error, PermissionError):
        error_type = "PermissionDenied"
    elif "DecompressionBomb" in err_cls:
        error_type = "DecompressionBomb"
    elif "UnidentifiedImage" in err_cls:
        error_type = "CorruptOrUnsupported"
    elif isinstance(error, (OSError, IOError)) and any(w in err_msg.lower() for w in ["broken", "corrupt", "truncated", "cannot identify"]):
        error_type = "CorruptImage"
    elif isinstance(error, ValueError):
        error_type = "ValidationError"
    else:
        error_type = err_cls or "ProcessingError"

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file_path": str(file_path),
        "file_name": file_path.name if isinstance(file_path, Path) else Path(file_path).name,
        "error_type": error_type,
        "error_message": err_msg,
        "import_id": import_id,
    }

    # 1. In JSONL schreiben
    try:
        log_dir = Path("data/logs")
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "failed_files.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as io_err:
        logger.warning("Konnte failed_files.jsonl nicht schreiben: %s", io_err)

    # 2. In SQLite erfassen
    try:
        from app.services.metadata_db import metadata_db
        metadata_db.log_ingest_error(
            file_path=str(file_path),
            file_name=file_path.name if isinstance(file_path, Path) else Path(file_path).name,
            error_type=error_type,
            error_message=err_msg,
            import_id=import_id,
        )
    except Exception as db_err:
        logger.warning("Konnte Ingest-Fehler nicht in SQLite erfassen: %s", db_err)
