import os
import shutil
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, BackgroundTasks, Query
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.auth import (
    User,
    ensure_item_accessible,
    get_current_user,
    is_cluster_blocked_for_user,
    is_item_blocked_for_user,
    is_viewer_only,
    require_admin,
    require_curator,
    require_viewer,
)
from app.core.security import (
    ALLOWED_IMAGE_EXTENSIONS,
    register_allowed_archive_dir,
    get_allowed_base_dirs,
    resolve_archive_path,
    validate_safe_findbuch_path,
)
from app.api.deps import get_indexing_service, get_clustering_service
from app.services.indexing_service import IndexingService
from app.services.clustering_service import ClusteringService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/archive", tags=["Archiv-Verwaltung & Upload"])


# --- Pydantic Schemas ---

class ScanFolderRequest(BaseModel):
    folder_path: str = Field(..., min_length=1, description="Absoluter oder relativer Pfad zum Bildordner")
    recursive: bool = Field(default=True, description="Auch Unterordner durchsuchen")


class IndexFolderRequest(BaseModel):
    folder_path: str = Field(..., min_length=1, description="Absoluter oder relativer Pfad zum Bildordner")
    batch_name: Optional[str] = Field(default=None, description="Sprechende Bestandsbezeichnung (z. B. 'Nachlass Pfarrer Müller 2026')")
    batch_notes: Optional[str] = Field(default=None, description="Optionale archivische Bemerkungen zum Bestand")
    recursive: bool = Field(default=True, description="Auch Unterordner durchsuchen")
    force: bool = Field(default=False, description="Erzwingt Neuindexierung bereits vorhandener Bilder")
    cluster_faces: bool = Field(default=True, description="Führt automatisches Clustering nach dem Einlesen aus")


class FindbuchSyncRequest(BaseModel):
    file_path: Optional[str] = Field(default=None, description="Pfad zur Findbuch-Datei auf dem Server")
    match_strategy: str = Field(default="auto", description="Abgleichsstrategie: 'auto', 'signature', 'filename'")
    overwrite_existing: bool = Field(default=False, description="Überschreibt vorhandene Metadaten")


class GeoreferenceImageRequest(BaseModel):
    file_path: str = Field(..., description="Pfad des Bildes")
    latitude: float = Field(..., description="Breitengrad (WGS84)")
    longitude: float = Field(..., description="Längengrad (WGS84)")
    parish_id: Optional[int] = Field(default=None, description="Optionale Verknüpfung mit Pfarreien-Kataster ID")
    diocese: Optional[str] = Field(default=None, description="Bistum")
    deanery: Optional[str] = Field(default=None, description="Dekanat")
    parish: Optional[str] = Field(default=None, description="Pfarrei")
    church_name: Optional[str] = Field(default=None, description="Kirche oder Sakralbau")
    building_type: Optional[str] = Field(default=None, description="Sakraler Baukörpertyp")


class BatchGeoreferenceRequest(BaseModel):
    file_paths: List[str] = Field(..., description="Liste von Bildpfaden")
    latitude: Optional[float] = Field(default=None, description="Breitengrad")
    longitude: Optional[float] = Field(default=None, description="Längengrad")
    parish_id: Optional[int] = Field(default=None, description="Pfarrei-Kataster ID")
    diocese: Optional[str] = Field(default=None, description="Bistum")
    deanery: Optional[str] = Field(default=None, description="Dekanat")
    parish: Optional[str] = Field(default=None, description="Pfarrei")
    church_name: Optional[str] = Field(default=None, description="Kirche oder Sakralbau")
    building_type: Optional[str] = Field(default=None, description="Sakraler Baukörpertyp")


class CreateGazetteerEntryRequest(BaseModel):
    diocese: str = Field(..., description="Bistum")
    deanery: str = Field(..., description="Dekanat")
    parish: str = Field(..., description="Pfarrei")
    church_name: str = Field(..., description="Kirche oder Sakralbau")
    patronage: Optional[str] = Field(default=None, description="Patrozinium")
    latitude: Optional[float] = Field(default=None, description="Breitengrad")
    longitude: Optional[float] = Field(default=None, description="Längengrad")
    building_type: Optional[str] = Field(default=None, description="Baukörpertyp")
    description: Optional[str] = Field(default=None, description="Beschreibung")
    alternate_names: Optional[str] = Field(default=None, description="Synonyme oder historische Namen")


# --- Endpunkte ---

@router.get("/registered-folders")
async def get_registered_folders(current_user: User = Depends(require_viewer)):
    """Gibt alle autorisierten Archiv-Verzeichnisse zurück."""
    base_dirs = get_allowed_base_dirs()
    return {
        "primary_dir": str(Path(settings.ARCHIVE_DATA_DIR).resolve()),
        "allowed_dirs": [str(p) for p in base_dirs],
    }


@router.get("/index-progress")
async def get_indexing_progress(current_user: User = Depends(require_viewer)):
    """Liefert den aktuellen Verarbeitungsstatus der Ordner-Indexierung in Echtzeit."""
    from app.services.indexing_service import get_current_indexing_progress, update_indexing_progress

    state = get_current_indexing_progress()

    # Liveness-Check des Worker-Prozesses (falls Betriebssystem den Prozess beendet hat)
    if state.get("is_running") and state.get("pid"):
        pid = state["pid"]
        alive = False
        try:
            os.kill(pid, 0)
            alive = True
        except ProcessLookupError:
            alive = False
        except PermissionError:
            alive = True
        except OSError:
            alive = False

        if not alive:
            logger.warning("Indexierungs-Worker (PID %d) existiert nicht mehr. Markiere Job als beendet.", pid)
            state["is_running"] = False
            state["finished"] = True
            if not state.get("error"):
                state["error"] = f"Der Hintergrund-Indexierungsprozess (PID {pid}) wurde unerwartet beendet."
            update_indexing_progress(state)

    return state


@router.get("/browse-folders")
def browse_folders(
    path: Optional[str] = None,
    admin: Optional[User] = Depends(require_admin),
):
    """
    Ermöglicht das grafische Navigieren durch Verzeichnisse im Web-Interface,
    um Archiv-Ordner ohne manuelles Tippen von Pfaden auswählen zu können.
    """
    if not path or not path.strip():
        # Standard: GVFS falls vorhanden, sonst Home
        gvfs_dir = Path(f"/run/user/{os.getuid()}/gvfs")
        if gvfs_dir.exists() and any(gvfs_dir.iterdir()):
            target_path = gvfs_dir
        else:
            target_path = Path.home()
    else:
        try:
            target_path = resolve_archive_path(path)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Ungültiger Pfad: {e}")

    if not target_path.exists():
        target_path = Path.home()
    if not target_path.is_dir():
        target_path = target_path.parent

    # Sandboxing: Zulässige Navigationswurzeln ermitteln
    allowed_roots: list[Path] = [
        Path.home().resolve(),
        Path(settings.ARCHIVE_DATA_DIR).resolve(),
    ]
    for d in get_allowed_base_dirs():
        if d not in allowed_roots:
            allowed_roots.append(d)

    for ext_root in [Path(f"/run/user/{os.getuid()}/gvfs"), Path("/media"), Path("/mnt")]:
        try:
            if ext_root.exists():
                r = ext_root.resolve()
                if r not in allowed_roots:
                    allowed_roots.append(r)
        except Exception:
            pass

    # Prüfe Sandboxing-Grenzen
    is_path_allowed = False
    for root in allowed_roots:
        try:
            if target_path == root or target_path.is_relative_to(root):
                is_path_allowed = True
                break
        except AttributeError:
            try:
                target_path.relative_to(root)
                is_path_allowed = True
                break
            except ValueError:
                continue

    if not is_path_allowed:
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Der gewählte Pfad liegt außerhalb der autorisierten Benutzer- und Archivbereiche.",
        )

    # Quick links (nur autorisierte Archiv- & Medienbereiche, kein System-Root '/')
    quick_links = []
    
    # 1. GVFS (NAS / SMB-Freigaben)
    gvfs_dir = Path(f"/run/user/{os.getuid()}/gvfs")
    if gvfs_dir.exists():
        quick_links.append({"label": "Netzlaufwerke (NAS/GVFS)", "path": str(gvfs_dir), "icon": "server"})

    # 2. Persönlicher Ordner (Home)
    home_dir = Path.home()
    quick_links.append({"label": "Persönlicher Ordner", "path": str(home_dir), "icon": "home"})

    # 3. Lokales Archiv-Datenverzeichnis
    data_dir = Path(settings.ARCHIVE_DATA_DIR).resolve()
    if data_dir.exists():
        quick_links.append({"label": "Projekt-Daten (data/)", "path": str(data_dir), "icon": "folder"})

    # 4. Externe Medien / Mounts
    for media_candidate in ["/media", "/mnt"]:
        mp = Path(media_candidate)
        try:
            if mp.exists() and any(mp.iterdir()):
                quick_links.append({"label": f"Laufwerke ({media_candidate})", "path": str(mp), "icon": "disc"})
        except Exception:
            pass

    # Unterverzeichnisse und Bilder zählen
    subdirs = []
    direct_images_count = 0
    try:
        for item in sorted(target_path.iterdir(), key=lambda x: x.name.lower()):
            if item.name.startswith("."):
                continue
            try:
                if item.is_dir():
                    has_children = False
                    try:
                        has_children = any(item.iterdir())
                    except Exception:
                        pass
                    subdirs.append({
                        "name": item.name,
                        "path": str(item),
                        "has_subdirs": has_children
                    })
                elif item.is_file() and item.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS:
                    direct_images_count += 1
            except (PermissionError, OSError):
                continue
    except PermissionError:
        raise HTTPException(status_code=403, detail="Keine Leseberechtigung für diesen Ordner.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Fehler beim Lesen des Ordners: {e}")

    parent_allowed = False
    if target_path.parent != target_path:
        for root in allowed_roots:
            try:
                if target_path.parent == root or target_path.parent.is_relative_to(root):
                    parent_allowed = True
                    break
            except (AttributeError, ValueError):
                continue
    parent_path = str(target_path.parent) if parent_allowed else None

    # Breadcrumbs
    parts = []
    curr = target_path
    while True:
        parts.insert(0, {"name": curr.name if curr.name else "/", "path": str(curr)})
        if curr.parent == curr:
            break
        curr = curr.parent

    is_gvfs = "gvfs" in str(target_path).lower() or str(target_path).startswith("/run/user/")
    gvfs_warning = (
        "Hinweis zur Ingest-Performance: Dieser Ordner liegt auf einer GVFS/FUSE-Freigabe. "
        "Für maximale Einlesegeschwindigkeit bei großen Beständen empfiehlt sich ein nativer Linux Kernel-Mount "
        "via CIFS/SMB (z. B. 'sudo mount -t cifs ...')."
        if is_gvfs else None
    )

    return {
        "status": "success",
        "current_path": str(target_path),
        "parent_path": parent_path,
        "breadcrumbs": parts,
        "subdirectories": subdirs,
        "direct_images_count": direct_images_count,
        "quick_links": quick_links,
        "is_gvfs": is_gvfs,
        "gvfs_warning": gvfs_warning,
    }


@router.post("/scan-folder")
def scan_folder(
    request: ScanFolderRequest,
    admin: Optional[User] = Depends(require_admin),
):
    """
    Schnelle Ordner-Vorschau: Prüft Pfad-Existenz, zählt vorhandene Bilddateien
    und gleicht sie mit bereits indexierten Aufnahmen in Qdrant ab.
    """
    path = resolve_archive_path(request.folder_path)

    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Pfad existiert nicht: {path}")
    if not path.is_dir():
        raise HTTPException(status_code=400, detail=f"Pfad ist kein Verzeichnis: {path}")

    # Dateien zählen
    iterator = path.rglob("*") if request.recursive else path.glob("*")
    image_files = []
    sample_files = []
    sidecars = 0

    for p in iterator:
        if p.is_file():
            suf = p.suffix.lower()
            if suf in ALLOWED_IMAGE_EXTENSIONS:
                image_files.append(p)
                if len(sample_files) < 10:
                    sample_files.append(p.name)
            elif suf == ".json":
                sidecars += 1

    # Registrierungsstatus prüfen
    allowed_dirs = [str(d.resolve()) for d in get_allowed_base_dirs()]
    abs_path_str = str(path.resolve())
    is_registered = abs_path_str in allowed_dirs or any(
        abs_path_str.startswith(d) for d in allowed_dirs if d != "/"
    )

    image_count = len(image_files)
    already_indexed_count = 0

    if image_count > 0:
        try:
            from app.services.indexing_service import UUID_NAMESPACE
            from app.services.qdrant_service import QdrantService
            import uuid

            qs = QdrantService()
            candidate_ids = []
            for img in image_files:
                try:
                    rel = img.relative_to(path).as_posix()
                except ValueError:
                    rel = img.name
                candidate_ids.append(str(uuid.uuid5(UUID_NAMESPACE, rel)))

            chunk_size = 100
            for i in range(0, len(candidate_ids), chunk_size):
                chunk = candidate_ids[i:i + chunk_size]
                pts = qs.client.retrieve(
                    collection_name=settings.COLLECTION_IMAGES,
                    ids=chunk,
                    with_payload=False,
                    with_vectors=False,
                )
                already_indexed_count += len(pts)
        except Exception as e:
            logger.debug("Fehler beim Prüfen existierender IDs in Qdrant: %s", e)

    new_images_count = max(0, image_count - already_indexed_count)
    is_fully_indexed = (image_count > 0 and already_indexed_count == image_count)
    is_partially_indexed = (image_count > 0 and 0 < already_indexed_count < image_count)

    return {
        "status": "success",
        "folder_path": str(path),
        "exists": True,
        "is_registered": is_registered,
        "image_count": image_count,
        "already_indexed_count": already_indexed_count,
        "new_images_count": new_images_count,
        "is_fully_indexed": is_fully_indexed,
        "is_partially_indexed": is_partially_indexed,
        "sidecar_count": sidecars,
        "sample_files": sample_files,
    }


def _ensure_no_indexing_worker_running() -> None:
    """Prüft, ob bereits ein aktiver Hintergrund-Indexierungsprozess läuft, und wirft ggf. HTTP 409."""
    from app.services.indexing_service import get_current_indexing_progress

    current_state = get_current_indexing_progress()
    if current_state.get("is_running"):
        worker_pid = current_state.get("pid")
        is_alive = False
        if worker_pid:
            try:
                os.kill(worker_pid, 0)
                is_alive = True
            except OSError:
                is_alive = False

        if is_alive:
            raise HTTPException(
                status_code=409,
                detail="Es läuft bereits eine Indexierung im Hintergrund. Bitte warten Sie, bis diese abgeschlossen ist.",
            )


def _spawn_indexing_worker(
    target_folder: Path,
    *,
    batch_name: Optional[str] = None,
    batch_notes: Optional[str] = None,
    recursive: bool = True,
    force: bool = False,
    cluster_faces: bool = False,
) -> dict:
    """Startet den isolierten Indexierungs-Worker als eigenen OS-Subprozess."""
    import subprocess
    import sys
    import uuid
    from datetime import datetime, timezone
    from app.services.indexing_service import update_indexing_progress

    new_job_id = uuid.uuid4().hex[:12]
    now_iso = datetime.now(timezone.utc).isoformat()
    update_indexing_progress({
        "job_id": new_job_id,
        "is_running": True,
        "finished": False,
        "folder_path": str(target_folder),
        "total_found": 0,
        "processed_count": 0,
        "current_file": "Starte isolierten Hintergrund-Worker...",
        "new_indexed": 0,
        "skipped": 0,
        "faces_detected": 0,
        "already_fully_indexed": False,
        "percent": 0,
        "error": None,
        "started_at": now_iso,
        "last_updated": now_iso,
        "clustering_status": None,
        "clustering_message": None,
    })

    log_dir = Path(".cache")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "indexing_worker.log"

    cmd = [
        sys.executable,
        "-m",
        "app.workers.indexing_worker",
        "--folder", str(target_folder),
        "--job-id", new_job_id,
        "--batch-id", f"batch_{new_job_id}",
    ]
    if batch_name and batch_name.strip():
        cmd.extend(["--batch-name", batch_name.strip()])
    if batch_notes and batch_notes.strip():
        cmd.extend(["--notes", batch_notes.strip()])
    cmd.append("--recursive" if recursive else "--no-recursive")
    if force:
        cmd.append("--force")
    if cluster_faces:
        cmd.append("--cluster-faces")

    log_handle = open(log_file, "a", encoding="utf-8")
    try:
        process = subprocess.Popen(
            cmd,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    finally:
        # Elternprozess benötigt das Handle nicht mehr; Kindprozess hält eigenen FD.
        log_handle.close()

    update_indexing_progress({"pid": process.pid})
    logger.info("Isolierter Indexierungs-Prozess gestartet (PID: %d, Job-ID: %s).", process.pid, new_job_id)

    return {
        "status": "started",
        "job_id": new_job_id,
        "pid": process.pid,
        "folder_path": str(target_folder),
        "message": "Indexierung wurde erfolgreich als isolierter Prozess gestartet.",
    }


@router.post("/index-folder")
async def index_existing_folder(
    request: IndexFolderRequest,
    admin: Optional[User] = Depends(require_admin),
):
    """
    Bindet einen bestehenden Ordner auf dem Rechner/Server ohne Verschieben ein
    und indexiert alle Bilder in einem vollständig isolierten Hintergrund-Subprozess.
    Schützt den Webserver dauerhaft vor Memory-Lecks, Heap-Fragmentierung und OOM-Kills.
    """
    path = resolve_archive_path(request.folder_path)

    if not path.is_dir():
        raise HTTPException(status_code=400, detail=f"Ungültiges Verzeichnis: {path}")

    _ensure_no_indexing_worker_running()

    registered_path = register_allowed_archive_dir(path, persist=True)
    logger.info("Ordner '%s' für Bildzugriff registriert.", registered_path)

    worker_info = _spawn_indexing_worker(
        registered_path,
        batch_name=request.batch_name,
        batch_notes=request.batch_notes,
        recursive=request.recursive,
        force=request.force,
        cluster_faces=request.cluster_faces,
    )
    from app.services.metadata_db import metadata_db
    metadata_db.add_audit_log(
        action="INDEX_FOLDER",
        target_type="FOLDER",
        target_id=str(registered_path),
        details={"batch_name": request.batch_name, "recursive": request.recursive, "job_id": worker_info.get("job_id")},
        operator=admin.username if isinstance(admin, User) else "admin",
    )
    return worker_info


@router.post("/upload")
async def upload_archive_images(
    files: List[UploadFile] = File(..., description="Eine oder mehrere Bilddateien oder Sidecar-JSONs"),
    subfolder: Optional[str] = Form(None, description="Optionaler Unterordner innerhalb des Archivs"),
    enable_clustering: bool = Form(default=True, description="Clustering nach Upload ausführen"),
    admin: Optional[User] = Depends(require_admin),
):
    """
    Nimmt per Drag-and-Drop hochgeladene Bilder (und optionale .json-Sidecars) per Chunk-Streaming
    mit Größenlimit und SHA-256-Dublettencheck entgegen und startet die Indexierung im isolierten Worker.
    """
    import hashlib
    from app.services.metadata_db import metadata_db

    base_target = Path(settings.ARCHIVE_DATA_DIR).resolve()
    if subfolder and subfolder.strip():
        safe_sub = Path(subfolder.strip()).name
        target_dir = base_target / safe_sub
    else:
        target_dir = base_target / "uploads"

    target_dir.mkdir(parents=True, exist_ok=True)
    max_bytes = max(1, getattr(settings, "MAX_UPLOAD_FILE_MB", 250)) * 1024 * 1024

    saved_images: List[Path] = []
    saved_sidecars: List[Path] = []
    duplicates_skipped: List[dict] = []

    for file in files:
        if not file.filename:
            continue
        safe_name = Path(file.filename).name
        target_path = target_dir / safe_name
        suffix = target_path.suffix.lower()

        if suffix not in ALLOWED_IMAGE_EXTENSIONS and suffix != ".json":
            continue

        tmp_path = target_dir / f".{safe_name}.part_{os.getpid()}"
        sha256 = hashlib.sha256()
        total_written = 0
        try:
            with open(tmp_path, "wb") as out:
                while True:
                    chunk = await file.read(65536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > max_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Datei '{safe_name}' überschreitet das Upload-Limit von {getattr(settings, 'MAX_UPLOAD_FILE_MB', 250)} MB.",
                        )
                    sha256.update(chunk)
                    out.write(chunk)

            if suffix != ".json":
                digest = sha256.hexdigest()
                existing = metadata_db.find_by_sha256(digest)
                if existing:
                    tmp_path.unlink(missing_ok=True)
                    duplicates_skipped.append({
                        "file_name": safe_name,
                        "sha256": digest,
                        "existing_path": existing.get("file_path"),
                    })
                    continue

            tmp_path.replace(target_path)
            if suffix == ".json":
                saved_sidecars.append(target_path)
            else:
                saved_images.append(target_path)
        except HTTPException:
            tmp_path.unlink(missing_ok=True)
            raise
        except Exception as e:
            tmp_path.unlink(missing_ok=True)
            logger.error("Fehler beim Speichern der Datei '%s': %s", safe_name, e)

    worker_info = None
    if saved_images:
        _ensure_no_indexing_worker_running()
        worker_info = _spawn_indexing_worker(
            target_dir,
            batch_name=f"Web-Upload ({target_dir.name})",
            recursive=False,
            force=False,
            cluster_faces=enable_clustering,
        )

    metadata_db.add_audit_log(
        action="UPLOAD_IMAGES",
        target_type="FOLDER",
        target_id=str(target_dir),
        details={
            "uploaded_images": len(saved_images),
            "uploaded_sidecars": len(saved_sidecars),
            "duplicates_skipped": len(duplicates_skipped),
        },
        operator=admin.username if isinstance(admin, User) else "admin",
    )

    return {
        "status": "started" if worker_info else "success",
        "target_directory": str(target_dir),
        "uploaded_images": len(saved_images),
        "uploaded_sidecars": len(saved_sidecars),
        "duplicates_skipped": duplicates_skipped,
        "job_id": worker_info["job_id"] if worker_info else None,
        "pid": worker_info["pid"] if worker_info else None,
        "items": [{"file_name": p.name, "file_path": str(p)} for p in saved_images],
    }


class TwoSidedNotesRequest(BaseModel):
    path: str = Field(..., description="Dateipfad des Vorder- oder Rückseitenbildes")
    notes: str = Field(..., description="Handschriftliche Notizen, Stempeltext oder Transkription")


@router.get("/two-sided")
def get_two_sided_info(
    path: str,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert Zweiblatt-Informationen (Recto/Verso) für ein Archivbild:
    Erkennt automatisch, ob eine zusammengehörige Rückseite existiert, und liefert
    Metadaten sowie Notizen.
    """
    from app.core.security import validate_safe_image_path
    from app.services.recto_verso_service import recto_verso_service

    safe_path = validate_safe_image_path(path)
    ensure_item_accessible(str(safe_path.resolve()), current_user)
    info = recto_verso_service.get_two_sided_info(safe_path)
    if is_viewer_only(current_user) and info.get("companion_path") and is_item_blocked_for_user(info["companion_path"], current_user):
        info["companion_exists"] = False
        info["companion_path"] = None
        info["companion_ocr_text"] = None
        info["verso_notes"] = None
    return info


@router.post("/two-sided/notes")
def save_two_sided_notes(
    req: TwoSidedNotesRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """
    Speichert oder aktualisiert Notizen / Transkriptionen der Rückseite
    und verknüpft sie mit beiden Blattseiten.
    """
    from app.core.security import validate_safe_image_path
    from app.services.recto_verso_service import recto_verso_service

    safe_path = validate_safe_image_path(req.path)
    success = recto_verso_service.save_verso_notes(safe_path, req.notes)
    if not success:
        raise HTTPException(status_code=500, detail="Konnte Rückseiten-Notizen nicht speichern.")

    return {
        "success": True,
        "path": str(safe_path),
        "notes": req.notes,
    }


# =========================================================================
# Optische Zeichenerkennung (OCR / HTR) & Handschriften-Transkription
# =========================================================================

class OcrExtractRequest(BaseModel):
    path: str = Field(..., description="Dateipfad des Archivbildes")
    languages: Optional[str] = Field(default=None, description="Tesseract-Sprachcode (z. B. 'deu', 'deu_latf', 'deu+eng')")
    psm: Optional[int] = Field(default=3, description="Page Segmentation Mode (3=Auto, 11=Sparse text/Stempel)")
    profile: Optional[str] = Field(default="auto", description="Erkennungsprofil ('auto', 'handwritten', 'printed', 'fraktur', 'stamp')")
    save_result: bool = Field(default=True, description="Ergebnis direkt in SQLite und Qdrant speichern")
    process_companion: bool = Field(default=False, description="Auch zugehörige Rückseite/Vorderseite erkennen falls vorhanden")


class OcrSaveRequest(BaseModel):
    path: str = Field(..., description="Dateipfad des Archivbildes")
    ocr_text: str = Field(..., description="Manuell korrigierter oder kuratierter OCR-Text")


@router.get("/ocr")
def get_ocr_details(
    path: str,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert den erkannten OCR-Text sowie Status und Zweiblatt-Zusammenhang für ein Digitalisat.
    """
    from app.core.security import validate_safe_image_path
    from app.services.metadata_db import metadata_db
    from app.services.ocr_service import ocr_service
    from app.services.recto_verso_service import recto_verso_service

    safe_path = validate_safe_image_path(path)
    abs_str = str(safe_path.resolve())
    ensure_item_accessible(abs_str, current_user)

    ocr_text = metadata_db.get_ocr_text(abs_str) or ""
    two_sided = recto_verso_service.get_two_sided_info(safe_path)

    return {
        "file_path": abs_str,
        "ocr_text": ocr_text,
        "engine_available": ocr_service.is_available(),
        "available_languages": ocr_service.get_available_languages(),
        "available_profiles": ocr_service.get_available_profiles(),
        "tessdata_dir": ocr_service.get_effective_tessdata_dir(),
        "is_two_sided": two_sided.get("is_two_sided", False),
        "sheet_role": two_sided.get("role", "single"),
        "companion_path": two_sided.get("companion_path"),
        "companion_ocr_text": two_sided.get("companion_ocr_text", ""),
        "verso_notes": two_sided.get("verso_notes", ""),
    }


@router.post("/ocr/extract")
def extract_ocr(
    req: OcrExtractRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """
    Führt lokale OCR mit Tesseract 5 auf dem Bild durch.
    Optimiert für historische Digitalisate (Binarisierung, Kontrastnormierung, Stempelentdeckung).
    Kann bei Bedarf automatisch auch die Rückseite mitverarbeiten.
    """
    from app.core.security import validate_safe_image_path
    from app.services.metadata_db import metadata_db
    from app.services.ocr_service import ocr_service
    from app.services.recto_verso_service import recto_verso_service
    from qdrant_client.http import models as rest_models

    if not ocr_service.is_available():
        raise HTTPException(
            status_code=503,
            detail="Tesseract OCR ist auf dem Server nicht installiert oder nicht ausführbar.",
        )

    safe_path = validate_safe_image_path(req.path)
    abs_str = str(safe_path.resolve())

    # OCR / HTR ausführen
    profile_to_use = req.profile or getattr(settings, "OCR_DEFAULT_PROFILE", "auto")
    result = ocr_service.extract_text_from_image(
        safe_path,
        languages=req.languages,
        psm=req.psm or 3,
        profile=profile_to_use,
    )

    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=f"OCR-Fehler: {result.get('error')}")

    ocr_text = result.get("ocr_text", "")

    companion_result_text = None
    if req.process_companion:
        two_sided = recto_verso_service.detect_relationship(safe_path)
        if two_sided and two_sided.get("companion_path") and two_sided.get("companion_exists"):
            comp_path = validate_safe_image_path(two_sided["companion_path"])
            comp_res = ocr_service.extract_text_from_image(
                comp_path,
                languages=req.languages,
                psm=req.psm or 3,
                profile=profile_to_use,
            )
            companion_result_text = comp_res.get("ocr_text", "")
            if req.save_result:
                metadata_db.save_ocr_text(str(comp_path.resolve()), companion_result_text)

    if req.save_result:
        metadata_db.save_ocr_text(abs_str, ocr_text)
        metadata_db.add_audit_log(
            action="OCR_EXTRACT",
            target_type="IMAGE",
            target_id=abs_str,
            details={
                "word_count": result.get("word_count"),
                "language": result.get("language"),
                "profile": result.get("profile_used"),
            },
            operator=curator.username if curator else "curator",
        )

        # Qdrant Payload synchronisieren
        try:
            from app.api.deps import get_qdrant_service
            qdrant = get_qdrant_service()
            records, _ = qdrant.client.scroll(
                collection_name=settings.COLLECTION_IMAGES,
                scroll_filter=rest_models.Filter(
                    should=[
                        rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=abs_str)),
                        rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=abs_str)),
                    ]
                ),
                limit=1,
                with_payload=False,
            )
            if records:
                qdrant.client.set_payload(
                    collection_name=settings.COLLECTION_IMAGES,
                    payload={"ocr_text": ocr_text},
                    points=[records[0].id],
                )
        except Exception as q_err:
            logger.debug("Qdrant Payload-Update nach OCR übersprungen: %s", q_err)

    return {
        "success": True,
        "file_path": abs_str,
        "ocr_text": ocr_text,
        "word_count": result.get("word_count", 0),
        "profile_used": result.get("profile_used", profile_to_use),
        "language": result.get("language"),
        "raw_text": result.get("raw_text", ""),
        "companion_ocr_text": companion_result_text,
    }


@router.post("/ocr/save")
def save_ocr(
    req: OcrSaveRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """
    Speichert redigierten/korrigierten OCR-Text transaktionssicher in SQLite und Qdrant.
    """
    from app.core.security import validate_safe_image_path
    from app.services.metadata_db import metadata_db
    from qdrant_client.http import models as rest_models

    safe_path = validate_safe_image_path(req.path)
    abs_str = str(safe_path.resolve())

    success = metadata_db.save_ocr_text(abs_str, req.ocr_text)
    if not success:
        raise HTTPException(status_code=500, detail="Konnte OCR-Text in Datenbank nicht speichern.")

    metadata_db.add_audit_log(
        action="OCR_SAVE",
        target_type="IMAGE",
        target_id=abs_str,
        details={"char_count": len(req.ocr_text)},
        operator=curator.username if curator else "curator",
    )

    try:
        from app.api.deps import get_qdrant_service
        qdrant = get_qdrant_service()
        records, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_IMAGES,
            scroll_filter=rest_models.Filter(
                should=[
                    rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=abs_str)),
                    rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=abs_str)),
                ]
            ),
            limit=1,
            with_payload=False,
        )
        if records:
            qdrant.client.set_payload(
                collection_name=settings.COLLECTION_IMAGES,
                payload={"ocr_text": req.ocr_text},
                points=[records[0].id],
            )
    except Exception as q_err:
        logger.debug("Qdrant Payload-Update nach OCR-Speichern übersprungen: %s", q_err)

    return {
        "success": True,
        "file_path": abs_str,
        "ocr_text": req.ocr_text,
    }


class BatchOcrRequest(BaseModel):
    only_verso: bool = Field(default=True, description="Nur Rückseiten (Verso) ohne OCR-Text verarbeiten")
    profile: str = Field(default="auto", description="OCR-Profil ('auto', 'handwritten', 'fraktur', 'printed', 'latin')")
    languages: Optional[str] = Field(default=None, description="Optionale Tesseract-Sprachen")
    limit: int = Field(default=200, ge=1, le=2000, description="Maximale Anzahl zu verarbeitender Scans")


import threading as _threading

_ocr_batch_lock = _threading.Lock()
_ocr_batch_state: dict = {
    "is_running": False,
    "total": 0,
    "processed": 0,
    "succeeded": 0,
    "failed": 0,
    "last_file": None,
    "error": None,
}


def _run_batch_ocr_worker(paths: List[str], profile: str, languages: Optional[str]) -> None:
    from app.services.ocr_service import ocr_service
    from app.services.metadata_db import metadata_db

    for p_str in paths:
        try:
            p = Path(p_str)
            if p.is_file():
                res = ocr_service.extract_text_from_image(p, languages=languages, profile=profile)
                text = (res.get("ocr_text") or "").strip()
                if text:
                    metadata_db.save_ocr_text(str(p.resolve()), text)
                with _ocr_batch_lock:
                    _ocr_batch_state["succeeded"] += 1
            else:
                with _ocr_batch_lock:
                    _ocr_batch_state["failed"] += 1
        except Exception as exc:
            logger.debug("Stapel-OCR Fehler bei %s: %s", p_str, exc)
            with _ocr_batch_lock:
                _ocr_batch_state["failed"] += 1
        finally:
            with _ocr_batch_lock:
                _ocr_batch_state["processed"] += 1
                _ocr_batch_state["last_file"] = Path(p_str).name

    with _ocr_batch_lock:
        _ocr_batch_state["is_running"] = False


@router.post("/ocr/batch")
def start_batch_ocr(
    req: BatchOcrRequest = BatchOcrRequest(),
    curator: Optional[User] = Depends(require_curator),
):
    """Startet eine asynchrone Stapel-OCR für alle Bilder/Rückseiten ohne gespeicherten OCR-Text."""
    from app.services.ocr_service import ocr_service
    from app.services.metadata_db import metadata_db

    if not ocr_service.is_available():
        raise HTTPException(status_code=503, detail="Tesseract OCR ist auf diesem System nicht verfügbar.")

    with _ocr_batch_lock:
        if _ocr_batch_state["is_running"]:
            raise HTTPException(status_code=409, detail="Es läuft bereits ein Stapel-OCR-Auftrag.")
        paths = metadata_db.get_paths_missing_ocr(only_verso=req.only_verso, limit=req.limit)
        if not paths:
            return {"status": "nothing_to_do", "total": 0}
        _ocr_batch_state.update({
            "is_running": True,
            "total": len(paths),
            "processed": 0,
            "succeeded": 0,
            "failed": 0,
            "last_file": None,
            "error": None,
        })

    worker = _threading.Thread(
        target=_run_batch_ocr_worker,
        args=(paths, req.profile, req.languages),
        daemon=True,
        name="OCRBatchWorker",
    )
    worker.start()
    return {"status": "started", "total": len(paths), "only_verso": req.only_verso}


@router.get("/ocr/batch/status")
def get_batch_ocr_status(curator: Optional[User] = Depends(require_curator)):
    """Liefert den Fortschritt des laufenden oder letzten Stapel-OCR-Auftrags."""
    with _ocr_batch_lock:
        return dict(_ocr_batch_state)



# =========================================================================
# Archivische Import-Historie & Akzessionsjournal (Provenienz & Rollback)
# =========================================================================

class UpdateBatchRequest(BaseModel):
    name: Optional[str] = Field(default=None, description="Aktualisierter Name des Bestands")
    notes: Optional[str] = Field(default=None, description="Aktualisierte archivische Notizen")


@router.get("/batches")
def get_import_batches(
    limit: int = 100,
    current_user: User = Depends(require_viewer),
):
    """Gibt die Liste aller erfassten Import-Chargen und Bestände zurück."""
    from app.services.metadata_db import metadata_db
    batches = metadata_db.list_import_batches(limit=limit)
    return {"batches": batches, "count": len(batches)}


@router.get("/batches/{batch_id}")
def get_import_batch_details(
    batch_id: str,
    current_user: User = Depends(require_viewer),
):
    """Liefert die Details einer einzelnen Import-Charge."""
    from app.services.metadata_db import metadata_db
    batch = metadata_db.get_import_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail=f"Import-Batch '{batch_id}' nicht gefunden.")
    return batch


@router.patch("/batches/{batch_id}")
def update_import_batch(
    batch_id: str,
    req: UpdateBatchRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Aktualisiert die Bestandsbezeichnung oder Notizen einer Charge."""
    from app.services.metadata_db import metadata_db
    batch = metadata_db.get_import_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail=f"Import-Batch '{batch_id}' nicht gefunden.")
    updated = metadata_db.update_import_batch(batch_id, notes=req.notes)
    if req.name and req.name.strip():
        try:
            with metadata_db._get_connection() as conn:
                conn.execute("UPDATE import_batches SET name = ? WHERE id = ?;", (req.name.strip(), batch_id))
                conn.commit()
            updated = metadata_db.get_import_batch(batch_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Fehler beim Umbenennen des Bestands: {e}")
    return updated


@router.delete("/batches/{batch_id}")
def rollback_import_batch(
    batch_id: str,
    admin: Optional[User] = Depends(require_admin),
):
    """
    Führt ein selektives Rollback für einen Import-Batch aus:
    Löscht alle zugehörigen Bild- und Gesichts-Vektorpunkte aus Qdrant
    sowie die Metadateneinträge aus SQLite.
    """
    from app.services.metadata_db import metadata_db
    from app.services.qdrant_service import QdrantService
    batch = metadata_db.get_import_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail=f"Import-Batch '{batch_id}' nicht gefunden.")

    qs = QdrantService()
    # 1. Aus Qdrant entfernen
    qdrant_res = qs.delete_by_import_id(batch_id)
    # 2. Aus SQLite entfernen
    deleted_from_db = metadata_db.delete_import_batch(batch_id)

    metadata_db.add_audit_log(
        action="ROLLBACK_IMPORT_BATCH",
        target_type="BATCH",
        target_id=batch_id,
        details={"batch_name": batch.get("name"), "deleted_from_db": deleted_from_db},
        operator=admin.username if isinstance(admin, User) else "admin",
    )

    logger.info("Rollback für Batch '%s' ('%s') erfolgreich durchgeführt.", batch_id, batch.get("name"))
    return {
        "status": "deleted",
        "batch_id": batch_id,
        "batch_name": batch.get("name"),
        "deleted_from_db": deleted_from_db,
        "qdrant": qdrant_res,
    }


# --- Reject- & Fehlerprotokoll Endpunkte (Kapitel 12) ---

@router.get("/ingest-errors")
def get_ingest_errors(
    unresolved_only: bool = True,
    limit: int = 100,
    offset: int = 0,
    import_id: Optional[str] = None,
    curator: Optional[User] = Depends(require_curator),
):
    """Gibt das strukturierte Reject- & Fehlerprotokoll zurück."""
    from app.services.metadata_db import metadata_db
    errors = metadata_db.get_ingest_errors(
        unresolved_only=unresolved_only, limit=limit, offset=offset, import_id=import_id
    )
    total_unresolved = metadata_db.count_ingest_errors(unresolved_only=True)
    total_all = metadata_db.count_ingest_errors(unresolved_only=False)

    return {
        "status": "success",
        "errors": errors,
        "total_unresolved": total_unresolved,
        "total_all": total_all,
        "limit": limit,
        "offset": offset,
    }


@router.post("/ingest-errors/{error_id}/retry")
def retry_ingest_error(
    error_id: int,
    indexing_service: IndexingService = Depends(get_indexing_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Versucht eine zuvor fehlgeschlagene Bilddatei erneut vorzubereiten und zu indexieren.
    Bei Erfolg wird der Fehler in der Fehler-Tabelle automatisch als gelöst markiert.
    """
    from app.services.metadata_db import metadata_db
    with metadata_db._get_connection() as conn:
        cursor = conn.execute("SELECT * FROM ingest_errors WHERE id = ?", (error_id,))
        row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"Fehlereintrag #{error_id} nicht gefunden.")

    err_record = dict(row)
    f_path = Path(err_record["file_path"])

    if not f_path.exists():
        raise HTTPException(status_code=400, detail=f"Datei {f_path} existiert nicht auf dem Dateisystem.")

    try:
        prep = indexing_service.prepare_image_data(f_path)
        success, num_faces, img_pt, fc_pts = indexing_service.process_prepared_image(
            prep, upsert=True, import_id=err_record.get("import_id")
        )
        if success and img_pt:
            metadata_db.resolve_ingest_error(error_id)
            return {
                "status": "success",
                "message": f"Datei '{f_path.name}' erfolgreich nachträglich indexiert ({num_faces} Gesichter erkannt).",
                "resolved": True,
            }
        else:
            raise HTTPException(status_code=500, detail="Bildanalyse lieferte keine Vektoren.")
    except Exception as e:
        logger.error("Wiederholungsversuch für %s fehlgeschlagen: %s", f_path, e)
        raise HTTPException(status_code=500, detail=f"Wiederholung fehlgeschlagen: {str(e)}")


@router.post("/ingest-errors/{error_id}/resolve")
def resolve_ingest_error(
    error_id: int,
    curator: Optional[User] = Depends(require_curator),
):
    """Markiert einen Ingest-Fehler manuell als gelöst."""
    from app.services.metadata_db import metadata_db
    success = metadata_db.resolve_ingest_error(error_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Fehlereintrag #{error_id} nicht gefunden.")
    return {"status": "success", "resolved_id": error_id}


@router.delete("/ingest-errors/resolved")
def clear_resolved_ingest_errors(
    curator: Optional[User] = Depends(require_curator),
):
    """Löscht alle bereits als gelöst markierten Ingest-Fehler."""
    from app.services.metadata_db import metadata_db
    cleared = metadata_db.clear_resolved_ingest_errors()
    return {"status": "success", "cleared_count": cleared}


# ==============================================================================
# 21. Archivische Findbuch-Synchronisation (100% Read-Only)
# ==============================================================================

@router.post("/findbuch/preview")
async def preview_findbuch_sync(
    file: Optional[UploadFile] = File(None),
    file_path: Optional[str] = Form(None),
    match_strategy: str = Form("auto"),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Simuliert den Abgleich eines externen Findbuchs (CSV, TSV, XML/EAD) mit bestehenden Digitalisaten.
    Liefert Übereinstimmungsquote und Vorschau der Metadatenanreicherungen ohne Schreiboperationen.
    """
    from app.services.findbuch_sync_service import findbuch_sync_service

    if file:
        content = await file.read()
        filename = file.filename or "findbuch.csv"
    elif file_path:
        p = validate_safe_findbuch_path(file_path)
        content = p.read_bytes()
        filename = p.name
    else:
        raise HTTPException(status_code=400, detail="Keine Findbuch-Datei übergeben (Upload oder file_path erforderlich).")

    try:
        report = findbuch_sync_service.preview_sync(content, filename, match_strategy=match_strategy)
        return report
    except Exception as e:
        logger.error("Fehler bei Findbuch-Vorschau: %s", e)
        raise HTTPException(status_code=500, detail=f"Fehler bei Findbuch-Vorschau: {str(e)}")


@router.post("/findbuch/sync")
async def apply_findbuch_sync(
    file: Optional[UploadFile] = File(None),
    file_path: Optional[str] = Form(None),
    match_strategy: str = Form("auto"),
    overwrite_existing: bool = Form(False),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Führt die deklarative Findbuch-Synchronisation durch (100% Read-Only Master-Storage).
    Reichert bestehende SQLite-Metadatensätze an und erzeugt KDG Audit-Log Einträge.
    """
    from app.services.findbuch_sync_service import findbuch_sync_service

    if file:
        content = await file.read()
        filename = file.filename or "findbuch.csv"
    elif file_path:
        p = validate_safe_findbuch_path(file_path)
        content = p.read_bytes()
        filename = p.name
    else:
        raise HTTPException(status_code=400, detail="Keine Findbuch-Datei übergeben.")

    try:
        op_name = curator.username if curator else "local_curator"
        result = findbuch_sync_service.apply_sync(
            content=content,
            filename=filename,
            match_strategy=match_strategy,
            overwrite_existing=overwrite_existing,
            operator=op_name,
        )
        return result
    except Exception as e:
        logger.error("Fehler bei Findbuch-Synchronisation: %s", e)
        raise HTTPException(status_code=500, detail=f"Fehler bei Findbuch-Synchronisation: {str(e)}")


# ==============================================================================
# 18. Pfarreien-Kataster & Visuelle Georeferenzierung
# ==============================================================================

@router.get("/gazetteer")
def get_gazetteer(
    diocese: Optional[str] = Query(None, description="Filter nach Bistum"),
    deanery: Optional[str] = Query(None, description="Filter nach Dekanat"),
    q: Optional[str] = Query(None, description="Suchbegriff für Pfarrei, Kirche, Patrozinium"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Liefert Einträge aus dem Pfarreien- und Sakralbaukataster."""
    from app.services.gazetteer_service import gazetteer_service
    results = gazetteer_service.search_gazetteer(
        diocese=diocese, deanery=deanery, query=q, limit=limit
    )
    return {"status": "success", "results": results, "count": len(results)}


@router.get("/gazetteer/tree")
def get_gazetteer_tree():
    """Gibt die hierarchische Gliederung (Bistum -> Dekanat -> Kirchen) zurück."""
    from app.services.gazetteer_service import gazetteer_service
    return {"status": "success", "tree": gazetteer_service.get_territorial_tree()}


@router.post("/gazetteer")
def add_gazetteer_entry(
    req: CreateGazetteerEntryRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Erstellt einen neuen Pfarrei- oder Sakralbau-Eintrag im Kataster."""
    from app.services.gazetteer_service import gazetteer_service
    entry_id = gazetteer_service.add_church(
        diocese=req.diocese,
        deanery=req.deanery,
        parish=req.parish,
        church_name=req.church_name,
        patronage=req.patronage,
        latitude=req.latitude,
        longitude=req.longitude,
        building_type=req.building_type,
        description=req.description,
        alternate_names=req.alternate_names,
    )
    if entry_id < 0:
        raise HTTPException(status_code=500, detail="Eintrag konnte nicht gespeichert werden.")
    return {"status": "success", "id": entry_id, "message": "Kataster-Eintrag erfolgreich angelegt."}


@router.get("/building-types")
def get_building_types():
    """Liefert alle vordefinierten sakralen Baukörpertypen mit Icons und Kategorien."""
    from app.services.gazetteer_service import gazetteer_service
    return {"status": "success", "building_types": gazetteer_service.get_building_types()}


@router.post("/images/georeference")
def georeference_single_image(
    req: GeoreferenceImageRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Verknüpft ein einzelnes Bild mit geografischen Koordinaten und pastoraler Hierarchie."""
    from app.services.gazetteer_service import gazetteer_service
    op = curator.username if curator else "curator"
    success = gazetteer_service.georeference_image(
        file_path=req.file_path,
        latitude=req.latitude,
        longitude=req.longitude,
        parish_id=req.parish_id,
        diocese=req.diocese,
        deanery=req.deanery,
        parish=req.parish,
        church_name=req.church_name,
        building_type=req.building_type,
        operator=op,
    )
    if not success:
        raise HTTPException(status_code=404, detail=f"Bild '{req.file_path}' konnte nicht aktualisiert werden.")
    return {"status": "success", "file_path": req.file_path, "latitude": req.latitude, "longitude": req.longitude}


@router.post("/images/batch-georeference")
def batch_georeference_images(
    req: BatchGeoreferenceRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Weist einer Bildauswahl gesammelt pastorale Metadaten oder Koordinaten zu."""
    from app.services.gazetteer_service import gazetteer_service
    op = curator.username if curator else "curator"
    count = gazetteer_service.batch_georeference(
        file_paths=req.file_paths,
        latitude=req.latitude,
        longitude=req.longitude,
        parish_id=req.parish_id,
        diocese=req.diocese,
        deanery=req.deanery,
        parish=req.parish,
        church_name=req.church_name,
        building_type=req.building_type,
        operator=op,
    )
    return {"status": "success", "updated_count": count}


@router.get("/images/geo-points")
def get_georeferenced_points(
    diocese: Optional[str] = Query(None),
    parish: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=2000),
    current_user: Optional[User] = Depends(get_current_user),
):
    """Liefert alle georeferenzierten Digitalisate für die interaktive Leaflet-Karte."""
    from app.services.gazetteer_service import gazetteer_service
    points = gazetteer_service.get_geo_images_for_map(diocese=diocese, parish=parish, limit=limit)
    if is_viewer_only(current_user):
        points = [pt for pt in points if not is_item_blocked_for_user(pt.get("file_path"), current_user)]
    return {"status": "success", "count": len(points), "points": points}


@router.get("/geo-search")
def search_geo_radius(
    lat: float = Query(..., description="Breitengrad des Suchzentrums"),
    lon: float = Query(..., description="Längengrad des Suchzentrums"),
    radius_km: float = Query(10.0, ge=0.1, le=200.0, description="Suchradius in Kilometern"),
    limit: int = Query(50, ge=1, le=200),
    current_user: Optional[User] = Depends(get_current_user),
):
    """Sucht Digitalisate im Umkreis (Haversine-Distanz) um gegebene Koordinaten."""
    from app.services.gazetteer_service import gazetteer_service
    results = gazetteer_service.search_by_geo_radius(latitude=lat, longitude=lon, radius_km=radius_km, limit=limit)
    if is_viewer_only(current_user):
        results = [r for r in results if not is_item_blocked_for_user(r.get("file_path"), current_user)]
    return {"status": "success", "center": {"lat": lat, "lon": lon}, "radius_km": radius_km, "count": len(results), "results": results}


# =============================================================================
# Konservatorische Zustandsdokumentation & ICOM-Schadenskartierung (Kapitel 17)
# =============================================================================

class DamageAnnotationRequest(BaseModel):
    file_path: str = Field(..., description="Dateipfad des Archivbildes")
    damage_type: str = Field(..., description="Schadensart (z. B. silver_mirroring, foxing_mold, tears_creases, etc.)")
    severity: str = Field("moderate", description="Schweregrad: minor, moderate, critical")
    box_x: float = Field(0.0, description="X-Koordinate in Prozent (0-100)")
    box_y: float = Field(0.0, description="Y-Koordinate in Prozent (0-100)")
    box_w: float = Field(0.0, description="Breite in Prozent (0-100)")
    box_h: float = Field(0.0, description="Höhe in Prozent (0-100)")
    description: Optional[str] = Field(None, description="Detailbeschreibung des Schadens")
    auto_update_level: bool = Field(True, description="Erhaltungsstufe bei Bedarf automatisch anpassen")


class PreservationStatusRequest(BaseModel):
    file_path: str = Field(..., description="Dateipfad des Archivbildes")
    preservation_level: str = Field(..., description="ICOM-Erhaltungsstufe: I, II, III oder IV")
    condition_notes: Optional[str] = Field(None, description="Konservierungs- und Zustandsprotokoll")
    carrier_type: Optional[str] = Field(None, description="Historischer Trägertyp")


@router.get("/conservation/damage-types")
def get_damage_types():
    """Liefert alle vordefinierten ICOM-Schadensarten mit Beschreibung und Ikonographie."""
    from app.services.conservation_service import conservation_service
    return {"status": "success", "damage_types": conservation_service.get_damage_types()}


@router.get("/conservation/preservation-levels")
def get_preservation_levels():
    """Liefert die standardisierten ICOM-Erhaltungsstufen I bis IV."""
    from app.services.conservation_service import conservation_service
    return {"status": "success", "preservation_levels": conservation_service.get_preservation_levels()}


@router.get("/conservation/carrier-types")
def get_carrier_types():
    """Liefert typische historische Fototrägermaterialien."""
    from app.services.conservation_service import conservation_service
    return {"status": "success", "carrier_types": conservation_service.get_carrier_types()}


@router.get("/conservation/damages")
def get_damages_for_image(
    file_path: str = Query(..., description="Dateipfad des Bildes"),
    current_user: Optional[User] = Depends(get_current_user),
):
    """Liest alle Schadensannotationen für ein Archivbild."""
    from app.services.conservation_service import conservation_service
    ensure_item_accessible(file_path, current_user)
    damages = conservation_service.get_damages_for_image(file_path)
    return {"status": "success", "file_path": file_path, "count": len(damages), "damages": damages}


@router.post("/conservation/damages")
def add_damage_annotation(
    req: DamageAnnotationRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Fügt einem Bild eine konservatorische Schadensmarkierung hinzu."""
    from app.services.conservation_service import conservation_service
    op = curator.username if curator else "curator"
    annotation = conservation_service.add_damage_annotation(
        file_path=req.file_path,
        damage_type=req.damage_type,
        severity=req.severity,
        box_x=req.box_x,
        box_y=req.box_y,
        box_w=req.box_w,
        box_h=req.box_h,
        description=req.description,
        created_by=op,
        auto_update_level=req.auto_update_level,
    )
    return {"status": "success", "annotation": annotation}


@router.delete("/conservation/damages/{annotation_id}")
def delete_damage_annotation(
    annotation_id: str,
    curator: Optional[User] = Depends(require_curator),
):
    """Löscht eine Schadensannotation anhand ihrer ID."""
    from app.services.conservation_service import conservation_service
    success = conservation_service.delete_damage_annotation(annotation_id)
    if not success:
        raise HTTPException(status_code=404, detail="Schadensannotation nicht gefunden.")
    return {"status": "success", "deleted_id": annotation_id}


@router.post("/conservation/status")
def update_preservation_status(
    req: PreservationStatusRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Setzt die ICOM-Erhaltungsstufe und Konservierungsnotizen für ein Archivbild."""
    from app.services.conservation_service import conservation_service
    try:
        success = conservation_service.set_preservation_status(
            file_path=req.file_path,
            preservation_level=req.preservation_level,
            condition_notes=req.condition_notes,
            carrier_type=req.carrier_type,
        )
        if not success:
            raise HTTPException(status_code=500, detail="Erhaltungsstatus konnte nicht aktualisiert werden.")
        return {
            "status": "success",
            "file_path": req.file_path,
            "preservation_level": req.preservation_level,
            "condition_notes": req.condition_notes,
            "carrier_type": req.carrier_type,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/conservation/summary")
def get_conservation_summary():
    """Liefert archivweite Statistiken zu Erhaltungsstufen und Schadensarten."""
    from app.services.conservation_service import conservation_service
    summary = conservation_service.get_conservation_summary()
    return {"status": "success", "summary": summary}


# =============================================================================
# Biografisches Lebenszeit-Tracking (Kapitel 22)
# =============================================================================

class PersonBiographyRequest(BaseModel):
    canonical_name: Optional[str] = Field(None, description="Vollständiger kanonischer Name der Person")
    birth_year: Optional[int] = Field(None, description="Geburtsjahr (z. B. 1908)")
    death_year: Optional[int] = Field(None, description="Sterbejahr (z. B. 1984)")
    ordination_year: Optional[int] = Field(None, description="Jahr der Priesterweihe / Ordensprofess")
    consecration_year: Optional[int] = Field(None, description="Jahr der Bischofsweihe / Abtsbenediktion")
    biographical_notes: Optional[str] = Field(None, description="Biografische Notizen, Stationen, Ämter")
    gnd_id: Optional[str] = Field(None, description="GND-Normdaten-Identifier (z. B. 118590359)")


@router.get("/persons/{cluster_id}/biography")
def get_person_biography(
    cluster_id: str,
    current_user: Optional[User] = Depends(get_current_user),
):
    """Liest die biografischen Lebensdaten zu einem Personen-Cluster."""
    from app.services.lifeline_service import lifeline_service
    if is_cluster_blocked_for_user(cluster_id, current_user):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Für diese Person besteht ein archivischer Schutzvermerk (KDG § 29).",
        )
    bio = lifeline_service.get_biography(cluster_id)
    return {"status": "success", "cluster_id": cluster_id, "biography": bio}


@router.post("/persons/{cluster_id}/biography")
def save_person_biography(
    cluster_id: str,
    req: PersonBiographyRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Speichert oder aktualisiert biografische Lebensdaten zu einem Personen-Cluster."""
    from app.services.lifeline_service import lifeline_service
    bio = lifeline_service.upsert_biography(
        cluster_id=cluster_id,
        canonical_name=req.canonical_name,
        birth_year=req.birth_year,
        death_year=req.death_year,
        ordination_year=req.ordination_year,
        consecration_year=req.consecration_year,
        biographical_notes=req.biographical_notes,
        gnd_id=req.gnd_id,
    )
    return {"status": "success", "cluster_id": cluster_id, "biography": bio}


@router.get("/persons/{cluster_id}/timeline")
def get_person_lifeline(
    cluster_id: str,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """Liefert chronologisch sortierte Porträts mit geschätztem Lebensalter zum Aufnahmezeitpunkt."""
    from app.services.lifeline_service import lifeline_service

    if is_cluster_blocked_for_user(cluster_id, current_user):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Für diese Person besteht ein archivischer Schutzvermerk (KDG § 29).",
        )

    details = clustering_service.get_cluster_details(cluster_id)
    if not details:
        raise HTTPException(status_code=404, detail=f"Personen-Cluster '{cluster_id}' nicht gefunden.")

    faces = details.get("faces", [])
    if is_viewer_only(current_user):
        faces = [f for f in faces if not is_item_blocked_for_user(f.get("file_path"), current_user)]

    timeline = lifeline_service.build_cluster_timeline(cluster_id=cluster_id, faces=faces)
    return {"status": "success", "data": timeline}


@router.get("/persons/lifeline-suggestions")
def get_cross_decade_lifeline_suggestions(
    min_year_gap: int = Query(15, ge=5, le=50, description="Mindestzeitabstand in Jahren"),
    max_year_gap: int = Query(65, ge=20, le=90, description="Maximaler Zeitabstand in Jahren"),
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Sucht archivweit nach Personen-Clustern, die dieselbe Persönlichkeit in unterschiedlichen
    Lebensaltern darstellen könnten (Age-Invariant Face Tracking über Jahrzehnte hinweg).
    """
    from app.services.lifeline_service import lifeline_service

    clusters = clustering_service.get_clusters(include_preview=True, include_faces=True)
    suggestions = lifeline_service.generate_cross_decade_suggestions(
        clusters=clusters,
        min_year_gap=min_year_gap,
        max_year_gap=max_year_gap,
    )
    return {"status": "success", "count": len(suggestions), "suggestions": suggestions}


# ==============================================================================
# PHASE 4: KDG-AMPEL, DIN-EN-16095 DOSSIER, FOTOATELIER-LEXIKON & PLAUSIBILITÄT
# ==============================================================================


class PhotoStudioRequest(BaseModel):
    name: str = Field(..., min_length=2)
    city: Optional[str] = None
    address: Optional[str] = None
    active_from: Optional[int] = Field(None, ge=1800, le=2100)
    active_to: Optional[int] = Field(None, ge=1800, le=2100)
    patterns: List[str] = Field(default_factory=list)
    notes: Optional[str] = None


@router.get("/kdg/protection-traffic-light")
def get_kdg_protection_traffic_light(
    within_days: int = Query(90, ge=1, le=3650, description="Vorschauzeitraum für bald ablaufende Fristen"),
    curator: Optional[User] = Depends(require_curator),
):
    """Liefert die KDG-Schutzfristen-Ampel (abgelaufen, bald ablaufend, aktiv) für Kuratoren."""
    from app.services.metadata_db import metadata_db
    return {"status": "success", **metadata_db.get_expiring_protections(within_days=within_days)}


@router.get("/conservation/dossier/pdf")
def export_conservation_dossier_pdf(
    file_path: Optional[str] = Query(None, description="Einzelnes Bild für das Restaurierungs-Dossier"),
    min_level: str = Query("III", description="Minimale Erhaltungsstufe ('I'..'IV'), falls kein file_path angegeben"),
    curator: Optional[User] = Depends(require_curator),
):
    """Exportiert ein druckfähiges DIN-EN-16095-Restaurierungs-Dossier (PDF) inklusive Schadensmarkierungen."""
    from fastapi.responses import Response
    from app.core.security import validate_safe_image_path
    from app.services.conservation_service import conservation_service
    from app.services.metadata_db import metadata_db
    from app.services.pdf_export_service import pdf_export_service

    items: List[dict] = []
    if file_path:
        safe = validate_safe_image_path(file_path)
        abs_str = str(safe.resolve())
        meta = metadata_db.get_metadata(abs_str) or {"file_path": abs_str, "file_name": safe.name}
        meta["damages"] = conservation_service.get_damages_for_image(abs_str)
        items.append(meta)
    else:
        level_order = {"I": 1, "II": 2, "III": 3, "IV": 4}
        min_rank = level_order.get(min_level.upper(), 3)
        with metadata_db._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM metadata WHERE preservation_level IS NOT NULL ORDER BY preservation_level DESC, updated_at DESC LIMIT 50;"
            ).fetchall()
        for r in rows:
            d = dict(r)
            if level_order.get((d.get("preservation_level") or "I").upper(), 1) >= min_rank:
                d["damages"] = conservation_service.get_damages_for_image(d["file_path"])
                items.append(d)

    if not items:
        raise HTTPException(status_code=404, detail="Keine passenden Objekte für das Restaurierungs-Dossier gefunden.")

    pdf_bytes = pdf_export_service.generate_conservation_dossier_pdf(items)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="Restaurierungs_Dossier_DIN_EN_16095.pdf"'},
    )


@router.get("/intelligence/studios")
def list_photo_studios(curator: Optional[User] = Depends(require_curator)):
    """Listet alle Einträge im lokalen Fotoatelier- & Stempel-Lexikon."""
    from app.services.metadata_db import metadata_db
    studios = metadata_db.list_photo_studios()
    return {"status": "success", "count": len(studios), "studios": studios}


@router.post("/intelligence/studios")
def upsert_photo_studio(
    req: PhotoStudioRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Legt einen neuen Atelier-Eintrag zur automatischen Stempel-Datierung an oder aktualisiert ihn."""
    from app.services.metadata_db import metadata_db
    studio = metadata_db.upsert_photo_studio(
        name=req.name,
        city=req.city,
        address=req.address,
        active_from=req.active_from,
        active_to=req.active_to,
        patterns=req.patterns,
        notes=req.notes,
    )
    return {"status": "success", "studio": studio}


@router.get("/intelligence/analyze")
def analyze_image_archive_intelligence(
    path: str = Query(..., description="Dateipfad des Archivbildes"),
    curator: Optional[User] = Depends(require_curator),
):
    """Prüft Studio-Stempel-Datierung, klerikale Amtszeiten und Kirchenjahr-Ereignisse."""
    from app.core.security import validate_safe_image_path
    from app.services.archive_intelligence_service import analyze_image_intelligence

    safe = validate_safe_image_path(path)
    return {"status": "success", **analyze_image_intelligence(str(safe.resolve()))}



