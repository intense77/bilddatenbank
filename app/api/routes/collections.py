"""
REST-API Endpunkte für persistente Kuratoren-Mappen und Publikations-Pakete (Druckerei-ZIP).
"""

import logging
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.core.auth import User, get_current_user, is_viewer_only, require_curator, require_viewer
from app.core.security import resolve_archive_path
from app.services.collection_service import collection_service
from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/collections", tags=["Kuratoren-Mappen & Publikation"])


class CollectionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150, description="Name der Kuratoren-Mappe")
    description: Optional[str] = Field(default="", max_length=1000, description="Optionale Beschreibung")
    items: Optional[List[Dict[str, Any]]] = Field(default=[], description="Initiale Liste von Bildobjekten oder Pfaden")


class CollectionUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)


class CollectionItemAddRequest(BaseModel):
    items: List[Dict[str, Any]] = Field(..., min_length=1, description="Hinzuzufügende Bilder")


class CollectionItemRemoveRequest(BaseModel):
    file_path: str = Field(..., min_length=1, description="Pfad des zu entfernenden Bildes")


class CollectionSyncRequest(BaseModel):
    items: List[Dict[str, Any]] = Field(default=[], description="Neue vollständige Liste für die Mappe")


@router.get("", response_model=List[Dict[str, Any]])
def list_collections(user: User = Depends(require_viewer)):
    """Gibt alle persistenten Kuratoren-Mappen mit Kennzahlen und Vorschaubildern zurück."""
    return collection_service.list_collections()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_collection(
    req: CollectionCreateRequest,
    user: User = Depends(require_curator),
):
    """Erstellt eine neue Kuratoren-Mappe (erfordert Kurator- oder Admin-Rechte)."""
    return collection_service.create_collection(
        name=req.name,
        description=req.description or "",
        created_by=user.username,
        initial_items=req.items,
    )


@router.get("/{collection_id}")
def get_collection(
    collection_id: str,
    user: User = Depends(require_viewer),
):
    """Liest die Details und alle enthaltenen Bilder einer Kuratoren-Mappe aus."""
    coll = collection_service.get_collection(collection_id)
    if not coll:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )
    return coll


@router.patch("/{collection_id}")
def update_collection(
    collection_id: str,
    req: CollectionUpdateRequest,
    user: User = Depends(require_curator),
):
    """Aktualisiert Metadaten (Name, Beschreibung) einer Kuratoren-Mappe."""
    existing = collection_service.get_collection(collection_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )

    success = collection_service.update_collection(
        collection_id=collection_id,
        name=req.name,
        description=req.description,
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Mappe konnte nicht aktualisiert werden.",
        )
    return collection_service.get_collection(collection_id)


@router.delete("/{collection_id}")
def delete_collection(
    collection_id: str,
    user: User = Depends(require_curator),
):
    """Löscht eine Kuratoren-Mappe dauerhaft (Originalscans bleiben unangetastet)."""
    existing = collection_service.get_collection(collection_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )

    success = collection_service.delete_collection(collection_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Mappe konnte nicht gelöscht werden.",
        )
    return {"status": "success", "message": f"Mappe '{existing.get('name')}' gelöscht."}


@router.post("/{collection_id}/items")
def add_items_to_collection(
    collection_id: str,
    req: CollectionItemAddRequest,
    user: User = Depends(require_curator),
):
    """Fügt Bilder zu einer Kuratoren-Mappe hinzu."""
    existing = collection_service.get_collection(collection_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )

    added_count = collection_service.add_items(collection_id, req.items)
    return {
        "status": "success",
        "added_count": added_count,
        "collection": collection_service.get_collection(collection_id),
    }


@router.delete("/{collection_id}/items")
def remove_item_from_collection(
    collection_id: str,
    req: CollectionItemRemoveRequest,
    user: User = Depends(require_curator),
):
    """Entfernt ein Bild aus einer Kuratoren-Mappe."""
    existing = collection_service.get_collection(collection_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )

    success = collection_service.remove_item(collection_id, req.file_path)
    return {"status": "success" if success else "not_found"}


@router.put("/{collection_id}/items")
def set_collection_items(
    collection_id: str,
    req: CollectionSyncRequest,
    user: User = Depends(require_curator),
):
    """Synchronisiert die gesamte Bildliste einer Mappe (z. B. Übernahme aus dem Leuchttisch)."""
    existing = collection_service.get_collection(collection_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
        )

    success = collection_service.set_items(collection_id, req.items)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Inhalt der Mappe konnte nicht synchronisiert werden.",
        )
    return collection_service.get_collection(collection_id)


@router.get("/{collection_id}/export-publication-zip")
def export_publication_zip(
    collection_id: str,
    archive_name: str = Query("Historisches Bildarchiv", description="Name des Archivs für Bildnachweis"),
    include_pdf: bool = Query(True, description="PDF-Bildnachweis beilegen"),
    include_csv: bool = Query(True, description="Redaktions-CSV beilegen"),
    user: User = Depends(require_viewer),
):
    """
    Erstellt das vollständige Druckerei- & Publikations-ZIP-Paket mit:
    - Master-Originalen in voller Auflösung
    - Druckfähigem DIN A4 PDF-Bildnachweis
    - Excel/CSV-Bildnachweistabelle
    - Maschinenlesbaren JSON-Metadaten
    - Technischem Datenblatt (LIESMICH_DRUCKEREI.txt)
    """
    try:
        coll = collection_service.get_collection(collection_id)
        if not coll:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Kuratoren-Mappe mit ID '{collection_id}' existiert nicht.",
            )

        if is_viewer_only(user):
            for it in coll.get("items", []):
                fp = it.get("file_path")
                if fp and (
                    metadata_db.is_item_blocked(fp)
                    or metadata_db.is_item_blocked(str(resolve_archive_path(fp)))
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Export verweigert: Die Mappe enthält Dokumente mit aktiver Schutzfrist (KDG § 29).",
                    )

        zip_bytes = collection_service.generate_publication_zip(
            collection_id=collection_id,
            archive_name=archive_name,
            include_pdf=include_pdf,
            include_csv=include_csv,
        )

        safe_name = "".join(c for c in coll.get("name", "Mappe") if c.isalnum() or c in "._- ")[:40].strip()
        filename = f"Publikationspaket_{safe_name.replace(' ', '_')}.zip"

        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-cache",
            },
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error("Fehler beim Erstellen des Publikations-Pakets: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Publikations-Paket konnte nicht generiert werden: {e}",
        )
