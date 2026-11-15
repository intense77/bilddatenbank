import logging
import re
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from app.api.deps import get_qdrant_service, clear_face_service_cache
from app.core.config import settings
from app.core.auth import User, require_admin, require_curator
from app.services.qdrant_service import QdrantService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/system", tags=["System"])


class FaceRecognitionToggleRequest(BaseModel):
    enabled: bool = Field(..., description="True aktiviert die biometrische Gesichtserkennung, False schaltet sie ab.")


@router.post("/settings/face-recognition")
def toggle_face_recognition(
    request: FaceRecognitionToggleRequest,
    admin: User = Depends(require_admin),
):
    """
    Schaltet die biometrische Gesichtserkennung zur Laufzeit um und persistiert
    die Einstellung in der .env-Datei für zukünftige Server-Neustarts.
    """
    settings.ENABLE_FACE_RECOGNITION = request.enabled
    clear_face_service_cache()

    # Persistiere Einstellung in .env
    env_path = Path(".env")
    if env_path.exists():
        try:
            content = env_path.read_text(encoding="utf-8")
            val_str = "true" if request.enabled else "false"
            if re.search(r"^\s*ENABLE_FACE_RECOGNITION\s*=", content, flags=re.MULTILINE):
                content = re.sub(
                    r"^\s*ENABLE_FACE_RECOGNITION\s*=.*$",
                    f"ENABLE_FACE_RECOGNITION={val_str}",
                    content,
                    flags=re.MULTILINE,
                )
            else:
                content += f"\nENABLE_FACE_RECOGNITION={val_str}\n"
            env_path.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.warning("Konnte .env nicht aktualisieren: %s", e)

    return {
        "status": "success",
        "face_recognition_enabled": settings.ENABLE_FACE_RECOGNITION,
        "message": "Biometrische Gesichtserkennung aktiviert" if request.enabled else "Biometrische Gesichtserkennung deaktiviert (DSGVO / Ressourcensparen)",
    }



@router.get("/health")
def health_check(qdrant: QdrantService = Depends(get_qdrant_service)):
    """Prüft die Erreichbarkeit von Qdrant und gibt Statusinformationen zurück."""
    is_qdrant_healthy = qdrant.check_health()
    status_str = "healthy" if is_qdrant_healthy else "degraded"

    from app.core.system_profile import current_hardware_profile

    return {
        "status": status_str,
        "device": settings.effective_device,
        "configured_device": settings.DEVICE,
        "qdrant_reachable": is_qdrant_healthy,
        "face_recognition_enabled": settings.ENABLE_FACE_RECOGNITION,
        "version": settings.VERSION,
        "hardware_profile": current_hardware_profile.to_dict(),
    }


@router.get("/collections")
def get_collections_status(qdrant: QdrantService = Depends(get_qdrant_service)):
    """Gibt Metriken zu den Bild- und Gesichts-Collections zurück."""
    try:
        images_info = qdrant.get_collection_info(settings.COLLECTION_IMAGES)
        faces_info = qdrant.get_collection_info(settings.COLLECTION_FACES)
        return {
            settings.COLLECTION_IMAGES: images_info,
            settings.COLLECTION_FACES: faces_info,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Fehler beim Abruf der Collections: {str(e)}")


@router.post("/prune")
def prune_database(
    dry_run: bool = Query(default=True, description="Wenn True, wird nur analysiert ohne zu löschen"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    admin: User = Depends(require_admin),
):
    """
    Prüft alle Einträge in Qdrant gegen das Archivverzeichnis und löscht verwaiste Datensätze (Art. 17 DSGVO).
    """
    source_dir = Path(settings.ARCHIVE_DATA_DIR).resolve()
    stats = qdrant.prune_orphaned_records(source_dir=source_dir, dry_run=dry_run)
    return stats


@router.get("/thumbnail-cache/stats")
def get_thumbnail_cache_stats():
    """Liefert Metriken zur Speichernutzung des lokalen WebP-Thumbnail-Caches."""
    from app.services.thumbnail_service import thumbnail_service
    return thumbnail_service.get_cache_stats()


@router.post("/thumbnail-cache/prune")
def prune_thumbnail_cache(
    target_mb: Optional[int] = Query(None, description="Zielgröße in MB (Standard: 80% des Limits)"),
    force: bool = Query(False, description="Erzwingt Bereinigung auch unterhalb des Limits"),
    admin: User = Depends(require_admin),
):
    """
    Bereinigt älteste WebP-Thumbnails und Gesichts-Crops (LRU: Least Recently Used),
    um Festplattenplatz freizugeben.
    """
    from app.services.thumbnail_service import thumbnail_service
    return thumbnail_service.prune_lru(target_mb=target_mb, force=force)


# --- Automatisierte Online-Snapshots & Backup-Rotation (Kapitel 29) ---

@router.post("/backup")
def create_system_backup(
    admin: Optional[User] = Depends(require_admin),
):
    """
    Führt ein atomares Online-Backup von SQLite und Qdrant-Snapshots aus.
    Rotiert alte Backups gemäß Aufbewahrungsrichtlinie (7 Tage täglich, 4 Wochen wöchentlich).
    """
    from app.services.backup_service import backup_service
    operator = admin.username if admin else "local_archivist"
    res = backup_service.create_backup(operator=operator)
    if not res.get("success"):
        raise HTTPException(status_code=500, detail=f"Backup fehlgeschlagen: {res.get('sqlite', {}).get('error')}")
    return res


@router.get("/backups")
def get_system_backups(
    curator: Optional[User] = Depends(require_curator),
):
    """Liefert Statistiken und eine Liste aller vorhandenen Online-Snapshots."""
    from app.services.backup_service import backup_service
    return {
        "status": "success",
        "stats": backup_service.get_backup_stats(),
        "backups": backup_service.list_backups(),
    }

