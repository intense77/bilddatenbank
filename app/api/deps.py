from functools import lru_cache
import gc
import logging
import threading
import time
from typing import Any, Dict, Optional
from fastapi import HTTPException
from app.core.config import settings
from app.services.qdrant_service import QdrantService
from app.services.clip_service import ClipService
from app.services.face_service import FaceService
from app.services.indexing_service import IndexingService
from app.services.clustering_service import ClusteringService

logger = logging.getLogger(__name__)

_ml_lock = threading.Lock()
_ml_last_used_ts: Optional[float] = None
_ml_idle_stop = threading.Event()
_ml_idle_thread: Optional[threading.Thread] = None


def _touch_ml_activity() -> None:
    global _ml_last_used_ts
    with _ml_lock:
        _ml_last_used_ts = time.monotonic()


@lru_cache(maxsize=1)
def get_qdrant_service() -> QdrantService:
    return QdrantService()


@lru_cache(maxsize=1)
def get_clip_service() -> ClipService:
    _touch_ml_activity()
    return ClipService()


@lru_cache(maxsize=1)
def get_face_service() -> FaceService:
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false). "
                   "Aktivieren Sie die Option in der .env-Datei, um biometrische Personensuchen durchzuführen.",
        )
    _touch_ml_activity()
    return FaceService()


@lru_cache(maxsize=1)
def get_indexing_service() -> IndexingService:
    face_svc = None
    if settings.ENABLE_FACE_RECOGNITION:
        try:
            face_svc = get_face_service()
        except HTTPException:
            face_svc = None

    return IndexingService(
        qdrant_service=get_qdrant_service(),
        clip_service=get_clip_service(),
        face_service=face_svc,
    )


@lru_cache(maxsize=1)
def get_clustering_service() -> ClusteringService:
    return ClusteringService(qdrant_service=get_qdrant_service())


@lru_cache(maxsize=1)
def get_variant_service():
    from app.services.variant_service import VariantService
    return VariantService(qdrant_service=get_qdrant_service())


@lru_cache(maxsize=1)
def get_image_rotation_service():
    from app.services.image_rotation_service import ImageRotationService
    from app.services.thumbnail_service import thumbnail_service
    return ImageRotationService(
        indexing_service=get_indexing_service(),
        thumbnail_service_instance=thumbnail_service,
    )


@lru_cache(maxsize=1)
def get_network_service():
    from app.services.network_service import NetworkService
    return NetworkService(qdrant_service=get_qdrant_service())


def clear_face_service_cache():
    """Löscht den Cache für get_face_service und get_indexing_service bei Schalterwechsel."""
    get_face_service.cache_clear()
    get_indexing_service.cache_clear()


def unload_ml_models(force: bool = False) -> Dict[str, Any]:
    """Entlädt im API-Prozess gecachte ML-Modelle (OpenCLIP / InsightFace) zur RAM-/VRAM-Freigabe."""
    global _ml_last_used_ts
    idle_limit = getattr(settings, "ML_IDLE_UNLOAD_SECONDS", 0)
    with _ml_lock:
        if not force:
            if idle_limit <= 0 or _ml_last_used_ts is None:
                return {"unloaded": False, "reason": "idle_unload_disabled_or_unused"}
            elapsed = time.monotonic() - _ml_last_used_ts
            if elapsed < idle_limit:
                return {"unloaded": False, "reason": "still_active", "idle_seconds": round(elapsed, 1)}
        _ml_last_used_ts = None

    get_clip_service.cache_clear()
    get_face_service.cache_clear()
    get_indexing_service.cache_clear()
    get_image_rotation_service.cache_clear()
    collected = gc.collect()

    cuda_cleared = False
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            cuda_cleared = True
    except Exception:
        pass

    logger.info("ML-Modelle im API-Prozess entladen (gc=%d, cuda_cleared=%s).", collected, cuda_cleared)
    return {"unloaded": True, "gc_collected": collected, "cuda_cleared": cuda_cleared}


def start_ml_idle_monitor() -> None:
    """Startet den optionalen Hintergrund-Monitor zum Entladen inaktiver ML-Modelle."""
    global _ml_idle_thread
    if getattr(settings, "ML_IDLE_UNLOAD_SECONDS", 0) <= 0:
        return
    if _ml_idle_thread is not None and _ml_idle_thread.is_alive():
        return
    _ml_idle_stop.clear()

    def _loop() -> None:
        check_interval = min(60, max(5, getattr(settings, "ML_IDLE_UNLOAD_SECONDS", 60) // 2))
        while not _ml_idle_stop.wait(timeout=check_interval):
            try:
                unload_ml_models(force=False)
            except Exception as exc:
                logger.debug("ML-Idle-Unload Fehler: %s", exc)

    _ml_idle_thread = threading.Thread(target=_loop, daemon=True, name="MLIdleMonitor")
    _ml_idle_thread.start()


def stop_ml_idle_monitor() -> None:
    _ml_idle_stop.set()
    if _ml_idle_thread is not None and _ml_idle_thread.is_alive():
        _ml_idle_thread.join(timeout=2.0)

