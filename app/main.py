import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.router import api_router
from app.api.deps import get_qdrant_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("archive_app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle-Management: Initialisiert Qdrant-Collections beim Start."""
    logger.info("Starte Anwendung '%s' (v%s)...", settings.PROJECT_NAME, settings.VERSION)
    qdrant = get_qdrant_service()
    if qdrant.check_health():
        logger.info("Verbindung zu Qdrant erfolgreich. Initialisiere Collections...")
        qdrant.init_collections()
        try:
            from app.api.deps import get_clustering_service
            clustering_svc = get_clustering_service()
            clustering_svc.sync_cluster_labels_with_qdrant()
        except Exception as e:
            logger.warning("Automatischer Sync der Personen-Cluster-Labels beim Start übersprungen: %s", e)
    else:
        logger.warning(
            "Qdrant ist unter %s:%d noch nicht erreichbar. "
            "Stellen Sie sicher, dass 'docker compose up -d' ausgeführt wurde.",
            settings.QDRANT_HOST,
            settings.QDRANT_PORT,
        )
    if getattr(settings, "FIXITY_AUTO_AUDIT_ENABLED", True):
        try:
            from app.services.fixity_service import fixity_service
            fixity_service.start_heartbeat_scheduler(
                getattr(settings, "FIXITY_AUTO_AUDIT_INTERVAL_HOURS", 24)
            )
        except Exception as e:
            logger.warning("Fixity-Heartbeat-Scheduler konnte nicht gestartet werden: %s", e)

    if getattr(settings, "BACKUP_AUTO_ENABLED", False):
        try:
            from app.services.backup_service import backup_service
            backup_service.start_scheduler(
                getattr(settings, "BACKUP_AUTO_INTERVAL_HOURS", 24)
            )
        except Exception as e:
            logger.warning("Automatischer Backup-Scheduler konnte nicht gestartet werden: %s", e)

    try:
        from app.services.metadata_db import metadata_db
        maint = metadata_db.run_maintenance()
        if maint.get("cleaned_sessions", 0) > 0:
            logger.info("Startup-Wartung: %d abgelaufene Sessions bereinigt.", maint["cleaned_sessions"])
    except Exception as e:
        logger.debug("SQLite-Startup-Wartung übersprungen: %s", e)

    if settings.AUTH_ENABLED:
        if settings.AUTH_SECRET_KEY == "historisches-archiv-geheimer-schluessel-2026":
            logger.warning("SICHERHEITSHINWEIS: Standard-AUTH_SECRET_KEY ist aktiv. Bitte in .env für Produktivbetrieb ändern.")
        if settings.AUTH_DEFAULT_ADMIN_PASSWORD == "archivadmin2026":
            logger.warning("SICHERHEITSHINWEIS: Standard-Admin-Passwort ist in Konfiguration hinterlegt. Bitte in .env und Benutzerverwaltung ändern.")

    if getattr(settings, "ML_IDLE_UNLOAD_SECONDS", 0) > 0:
        try:
            from app.api.deps import start_ml_idle_monitor
            start_ml_idle_monitor()
        except Exception as e:
            logger.debug("ML-Idle-Monitor konnte nicht gestartet werden: %s", e)

    yield
    try:
        from app.api.deps import stop_ml_idle_monitor
        stop_ml_idle_monitor()
    except Exception:
        pass
    try:
        from app.services.fixity_service import fixity_service
        fixity_service.stop_heartbeat_scheduler()
    except Exception:
        pass
    try:
        from app.services.backup_service import backup_service
        backup_service.stop_scheduler()
    except Exception:
        pass
    logger.info("Fahre Anwendung herunter...")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Datensparsames, lokales Bildarchiv-Suchsystem mit OpenCLIP und InsightFace/ArcFace.",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# CORS Middleware (konfigurierbar)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    path = request.url.path
    if not settings.DEBUG and path.lower() in ("/todo.html", "/static/todo.html"):
        return Response(status_code=404)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'self'"
    )

    client_host = request.client.host if request.client else ""
    trusted = getattr(settings, "TRUSTED_PROXY_HOSTS", ["127.0.0.1", "::1"]) or []
    is_https = (
        request.url.scheme == "https"
        or getattr(settings, "AUTH_COOKIE_SECURE", False)
        or (
            client_host in trusted
            and (request.headers.get("x-forwarded-proto") or "").strip().lower() == "https"
        )
    )
    if is_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    if path in ["/", "/index.html", "/app.js"] or path.endswith(".js"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

import os
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from app.api.routes.auth import router as auth_router
from app.api.search import router as search_router
from app.api.routes.archive import router as archive_router
from app.api.routes.iiif import router as iiif_router
from app.api.network import router as network_router
from app.api.thesaurus import router as thesaurus_router
from app.api.routes.collections import router as collections_router

app.include_router(api_router)
app.include_router(auth_router)
app.include_router(iiif_router)
app.include_router(search_router)
app.include_router(archive_router)
app.include_router(network_router)
app.include_router(thesaurus_router)
app.include_router(collections_router)


@app.get("/api")
def api_info():
    """Gibt Metadaten und Status der API zurück."""
    return {
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "docs_url": "/docs" if settings.DEBUG else None,
        "health_url": "/api/system/health",
        "collections": [settings.COLLECTION_IMAGES, settings.COLLECTION_FACES],
    }


# Statisches Frontend unter / bereitstellen
static_path = Path(__file__).resolve().parent.parent / "static"
static_path.mkdir(exist_ok=True)
app.mount("/", StaticFiles(directory=str(static_path), html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.SERVER_HOST, port=settings.SERVER_PORT, reload=True)
