import io
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import re
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from PIL import Image, ImageOps

from app.core.config import settings
from app.core.security import validate_safe_image_path
from app.core.auth import (
    Role,
    User,
    ensure_item_accessible,
    require_admin,
    require_curator,
    require_viewer,
    get_current_user,
    is_cluster_blocked_for_user,
    is_item_blocked_for_user,
    is_viewer_only,
)
from app.api.deps import (
    get_clip_service,
    get_face_service,
    get_qdrant_service,
    get_clustering_service,
    get_variant_service,
    get_image_rotation_service,
)
from app.services.clip_service import ClipService, load_image_rgb
from app.services.face_service import FaceService
from app.services.qdrant_service import QdrantService
from app.services.clustering_service import ClusteringService
from app.services.variant_service import VariantService
from app.services.thumbnail_service import thumbnail_service
from app.services.metadata_service import metadata_service
from app.services.metadata_db import metadata_db
from app.services.thesaurus_service import thesaurus_service
from qdrant_client.http import models as rest_models

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Suche & Cluster"])

UUID_NAMESPACE = uuid.UUID("3d4b6845-816b-4e45-8b3c-9ad51b5bbfcb")


# --- Pydantic Modelle ---

class SemanticSearchResult(BaseModel):
    file_path: str = Field(..., description="Absoluter Dateipfad des Bildes")
    file_name: Optional[str] = Field(None, description="Dateiname")
    score: float = Field(..., description="Cosine-Ähnlichkeitsscore (0.0 bis 1.0)")
    id: str = Field(..., description="Qdrant Point ID")
    title: Optional[str] = Field(None, description="Archivtitel / Objektbezeichnung")
    creator: Optional[str] = Field(None, description="Urheber / Fotograf / Künstler")
    date: Optional[str] = Field(None, description="Datierung / Entstehungsdatum")
    signature: Optional[str] = Field(None, description="Archivsignatur / Inventarnummer")
    description: Optional[str] = Field(None, description="Objektbeschreibung")
    keywords: Optional[List[str]] = Field(default=[], description="Schlagwörter")
    persons: Optional[List[str]] = Field(default=[], description="Erkannte & benannte Personen")
    is_stack: bool = Field(default=False, description="Zeigt an, ob dieses Bild einen Stapel aus Varianten/Duplikaten repräsentiert")
    variants_count: int = Field(default=0, description="Anzahl der im Stapel zusammengefassten Varianten")
    variants: Optional[List[Any]] = Field(default=[], description="Liste der zusammengefassten Varianten")
    variant_type: Optional[str] = Field(default=None, description="Klassifizierung: EXACT_DUPLICATE, FORMAT_VARIANT, SERIES_VARIANT")
    variant_label: Optional[str] = Field(default=None, description="Lesbare Bezeichnung der Beziehung")
    variant_similarity: Optional[float] = Field(default=None, description="Ähnlichkeits-Score zur primären Aufnahme")
    primary_id: Optional[str] = Field(default=None, description="ID der primären Aufnahme bei Varianten")
    match_type: Optional[str] = Field(default="clip", description="Art des Treffers: 'person', 'metadata', 'clip'")
    matched_query: Optional[str] = Field(default=None, description="Der Begriff oder Name, der den Treffer ausgelöst hat")
    iconclass: Optional[str] = Field(default=None, description="Iconclass-Notation christlicher Ikonographie")
    thesaurus_category: Optional[str] = Field(default=None, description="Kategorie im kirchlichen Thesaurus (z. B. Paramente, Vasa sacra)")
    latitude: Optional[float] = Field(default=None, description="Breitengrad WGS84")
    longitude: Optional[float] = Field(default=None, description="Längengrad WGS84")
    parish_id: Optional[int] = Field(default=None, description="Pfarreien-Kataster ID")
    diocese: Optional[str] = Field(default=None, description="Bistum")
    deanery: Optional[str] = Field(default=None, description="Dekanat")
    parish: Optional[str] = Field(default=None, description="Pfarrei")
    church_name: Optional[str] = Field(default=None, description="Kirche oder Sakralbau")
    building_type: Optional[str] = Field(default=None, description="Sakraler Baukörpertyp")
    text_snippet: Optional[str] = Field(default=None, description="Hervorgehobener Textausschnitt (KWIC) aus OCR/Rückseite")
    snippet_source: Optional[str] = Field(default=None, description="Quelle des Snippets (z. B. OCR-Volltext, Rückseiten-Notiz)")



class FaceSearchResult(BaseModel):
    id: str
    score: float
    file_path: str
    bbox: List[int]
    bbox_percent: Optional[Dict[str, float]] = None
    orig_width: Optional[int] = None
    orig_height: Optional[int] = None
    det_score: float
    cluster_id: Optional[str] = None
    label: Optional[str] = None
    curation_status: Optional[str] = None


class ClusterLabelRequest(BaseModel):
    label: str = Field(..., min_length=1, description="Klarname der Person, z. B. 'Bischof Müller'", json_schema_extra={"example": "Bischof Müller"})


class ClusterMergeRequest(BaseModel):
    source_cluster_id: str = Field(..., description="ID des Quell-Clusters, das aufgelöst wird", json_schema_extra={"example": "cluster_1"})
    target_cluster_id: str = Field(..., description="ID des Ziel-Clusters, in das integriert wird", json_schema_extra={"example": "cluster_0"})
    target_label: Optional[str] = Field(None, description="Optionaler gemeinsamer Name für das zusammengeführte Cluster", json_schema_extra={"example": "Bischof Ulrich"})


class RotateImageRequest(BaseModel):
    path: str = Field(..., description="Lokaler Dateipfad des Archivbildes")
    angle: int = Field(default=90, description="Drehwinkel in Grad: 90 (rechts/CW), 180, 270 bzw. -90 (links/CCW)")
    virtual: bool = Field(default=True, description="Wenn True (Standard): Revisionssichere virtuelle Drehung (Bitstream Preservation: Master unverändert)")


class ClusterFaceItem(BaseModel):
    face_id: str
    file_path: Optional[str] = None
    bbox: Optional[List[int]] = None
    bbox_percent: Optional[Dict[str, float]] = None
    orig_width: Optional[int] = None
    orig_height: Optional[int] = None
    det_score: Optional[float] = None
    curation_status: Optional[str] = None


class ClusterResponse(BaseModel):
    cluster_id: str
    label: Optional[str] = None
    face_count: int
    preview_image: Optional[str] = Field(None, description="Base64 Data-URL des Gesichts-Crops")
    faces: List[ClusterFaceItem] = []
    is_blocked: bool = Field(default=False, description="Sperrvermerk aktiv (KDG § 29 / Schutzfrist)")
    embargo_until: Optional[str] = Field(default=None, description="Ablaufdatum der archivischen Schutzfrist (ISO-Format)")
    protection_reason: Optional[str] = Field(default=None, description="Rechtsgrundlage / Notiz zum Sperrvermerk")
    privacy_status: Optional[str] = Field(default="PUBLIC", description="Datenschutz-Status: PUBLIC, RESTRICTED, BLOCKED")
    labeled_at: Optional[str] = Field(default=None, description="Zeitstempel der letzten Überprüfung/Benennung")
    labeled_by: Optional[str] = Field(default=None, description="Bearbeiter / Archivar")
    previous_labels: List[str] = Field(default_factory=list, description="Frühere Benennungen")
    curation_status: Optional[str] = Field(default="KI_AUTO", description="KI_AUTO oder VERIFIED")


class PersonProtectionRequest(BaseModel):
    is_blocked: bool = Field(..., description="Sperrvermerk aktivieren (True) oder aufheben (False)")
    embargo_until: Optional[str] = Field(None, description="Schutzfrist bis (ISO-Datum YYYY-MM-DD)")
    protection_reason: Optional[str] = Field(None, description="Rechtliche Begründung (z.B. KDG § 29 Schutzfrist lebende Person)")
    privacy_status: Optional[str] = Field("BLOCKED", description="Datenschutz-Status: PUBLIC, RESTRICTED, BLOCKED")


class ItemProtectionRequest(BaseModel):
    path: str = Field(..., description="Dateipfad des Archivdokuments")
    is_blocked: bool = Field(..., description="Sperrung aktivieren (True) oder aufheben (False)")
    embargo_until: Optional[str] = Field(None, description="Schutzfrist bis (ISO-Datum YYYY-MM-DD)")
    protection_reason: Optional[str] = Field(None, description="Rechtliche Begründung")
    access_status: Optional[str] = Field("RESTRICTED", description="Zugriffs-Status: PUBLIC, RESTRICTED, INTERNAL")


class ClusteringRunResponse(BaseModel):
    total_faces: int
    clusters_found: int
    clustered_faces: int
    noise_faces: int
    clusters: Dict[str, int] = {}
    message: Optional[str] = None


class CropSearchRequest(BaseModel):
    image_path: str = Field(..., description="Lokaler Pfad zum Referenzbild")
    x: float = Field(..., ge=0.0, description="X-Koordinate der linken oberen Ecke (relativ 0.0-1.0 oder Pixel)")
    y: float = Field(..., ge=0.0, description="Y-Koordinate der linken oberen Ecke (relativ 0.0-1.0 oder Pixel)")
    width: float = Field(..., gt=0.0, description="Breite der ausgewählten Region")
    height: float = Field(..., gt=0.0, description="Höhe der ausgewählten Region")
    is_normalized: bool = Field(default=True, description="True wenn x, y, width, height relativ im Intervall [0.0, 1.0] angegeben sind")
    limit: int = Field(default=24, ge=1, le=100)
    score_threshold: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    stack_variants: bool = Field(default=True, description="Fasst Varianten und Duplikate zu Bildstapeln zusammen")


def payload_matches_batch(
    payload: Dict[str, Any],
    target_batch_id: Optional[str],
    file_path: Optional[str] = None,
) -> bool:
    """Prüft strikt, ob ein Datenpunkt oder Metadatensatz zu einer bestimmten Import-Charge gehört."""
    if not target_batch_id:
        return True
    item_batch = payload.get("import_id")
    if not item_batch and file_path:
        meta = metadata_db.get_metadata(file_path)
        if meta:
            item_batch = meta.get("import_id")
    if target_batch_id == "batch_initial_legacy":
        return item_batch in ("batch_initial_legacy", None, "")
    return item_batch == target_batch_id


HISTORICAL_EPOCHS = {
    "kaiserreich": (1860, 1914),
    "weimar": (1914, 1939),
    "nachkrieg": (1939, 1965),
    "konzil": (1965, 1990),
    "modern": (1990, 2030),
}


def extract_year_from_item(date_val: Optional[Any], file_path: Optional[str] = None) -> Optional[int]:
    """
    Extrahiert ein 4-stelliges historisches Jahr (1500-2099) aus Datumsstrings
    (z.B. '2008:12:18 22:40:53', '2010-10-31', 'ca. 1895', '1924')
    oder aus Verzeichnispfaden (z.B. '/1928/', '/2009/August/', '1914_Kaiserreich').
    """
    pattern = r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)"
    if date_val:
        d_str = str(date_val).strip()
        m = re.search(pattern, d_str)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                pass
    if file_path:
        parts = Path(file_path).parts
        for part in reversed(parts):
            m = re.search(pattern, part)
            if m:
                try:
                    return int(m.group(1))
                except ValueError:
                    pass
    return None


def item_matches_facets(
    payload: Optional[Dict[str, Any]],
    file_path: str,
    meta_sq: Optional[Dict[str, Any]] = None,
    batch_id: Optional[str] = None,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    signature_filter: Optional[str] = None,
    creator_filter: Optional[str] = None,
    diocese_filter: Optional[str] = None,
    building_type_filter: Optional[str] = None,
) -> bool:
    """
    Prüft strikt, ob ein Datenpunkt die aktiven Facetten erfüllt:
    - Batch-Isolation (import_id)
    - Historischer Zeitraum (year_from / year_to)
    - Archivsignatur (signature_filter)
    - Fotograf / Urheber (creator_filter)
    - Territorium / Bistum (diocese_filter)
    - Sakraler Baukörper (building_type_filter)
    """
    payload = payload or {}
    meta_sq = meta_sq or {}

    # 1. Batch ID
    if batch_id and not payload_matches_batch(payload or meta_sq, batch_id, file_path):
        return False

    # 2. Historischer Zeitraum (Zeitleiste)
    if year_from is not None or year_to is not None:
        raw_date = meta_sq.get("date") or payload.get("date")
        item_year = extract_year_from_item(raw_date, file_path)
        if item_year is None:
            return False
        if year_from is not None and item_year < year_from:
            return False
        if year_to is not None and item_year > year_to:
            return False

    # 3. Archivsignatur
    if signature_filter and signature_filter.strip():
        sig = (meta_sq.get("signature") or payload.get("signature") or "").strip().lower()
        if signature_filter.strip().lower() not in sig:
            return False

    # 4. Fotograf / Urheber / Atelier
    if creator_filter and creator_filter.strip():
        cre = (meta_sq.get("creator") or payload.get("creator") or "").strip().lower()
        if creator_filter.strip().lower() not in cre:
            return False

    # 5. Bistum / Territorium
    if diocese_filter and diocese_filter.strip():
        dio = (meta_sq.get("diocese") or payload.get("diocese") or "").strip().lower()
        if diocese_filter.strip().lower() not in dio:
            return False

    # 6. Sakraler Baukörper
    if building_type_filter and building_type_filter.strip():
        bt = (meta_sq.get("building_type") or payload.get("building_type") or "").strip().lower()
        if building_type_filter.strip().lower() not in bt:
            return False

    return True


def _ensure_export_items_accessible(items: List[Any], current_user: Optional[User]) -> None:
    """Blockiert Exporte für Lesesaal-Nutzer, sobald mindestens ein Dokument gesperrt ist (KDG § 29)."""
    if not is_viewer_only(current_user):
        return
    for it in items:
        fp = getattr(it, "file_path", None) if not isinstance(it, dict) else it.get("file_path")
        ensure_item_accessible(
            fp,
            current_user,
            detail="Export verweigert: Mindestens ein ausgewähltes Dokument unterliegt einer aktiven archivischen Schutzfrist (KDG § 29).",
        )


# --- Endpunkte ---

@router.get("/search/facets")
def get_search_facets(current_user: Optional[User] = Depends(get_current_user)):
    """
    Liefert aggregierte Facetten für die historische Recherche:
    - Zeitraum & Jahresgrenzen für die Zeitleiste
    - Vordefinierte historische Epochen (Kaiserreich, Weimar, Nachkrieg, etc.)
    - Liste bekannter Fotografen / Ateliers
    - Liste vorhandener Archivsignaturen
    - Import-Bestände & Akzessionen
    """
    return metadata_db.get_facets_summary()


@router.get("/search/semantic", response_model=List[SemanticSearchResult])
def search_semantic(
    q: Optional[str] = Query(default="", description="Natürlicher Suchtext (z. B. 'historischer Marktplatz', 'Soldatenporträt')"),
    limit: int = Query(default=24, ge=1, le=100, description="Maximale Anzahl Ergebnisse pro Seite"),
    offset: int = Query(default=0, ge=0, description="Offset für Paginierung / Mehr laden"),
    score_threshold: Optional[float] = Query(default=None, ge=-1.0, le=1.0, description="Mindest-Ähnlichkeitsscore"),
    stack_variants: bool = Query(default=True, description="Fasst Varianten und Duplikate zu Bildstapeln zusammen"),
    batch_id: Optional[str] = Query(default=None, description="Optionaler Filter auf eine bestimmte Import-Charge"),
    year_from: Optional[int] = Query(default=None, description="Startjahr der historischen Zeitleiste (z. B. 1880)"),
    year_to: Optional[int] = Query(default=None, description="Endjahr der historischen Zeitleiste (z. B. 1950)"),
    epoch: Optional[str] = Query(default=None, description="Vordefinierte Epoche (z.B. 'kaiserreich', 'weimar', 'nachkrieg', 'konzil', 'modern')"),
    signature: Optional[str] = Query(default=None, description="Filter nach Archivsignatur / Signatur-Präfix"),
    creator: Optional[str] = Query(default=None, description="Filter nach Fotograf / Urheber / Atelier"),
    diocese: Optional[str] = Query(default=None, description="Filter nach Bistum / Territorium"),
    building_type: Optional[str] = Query(default=None, description="Filter nach sakralem Baukörper (z.B. Kirchturm, Hochaltar, Portal)"),
    clip_service: ClipService = Depends(get_clip_service),
    qdrant: QdrantService = Depends(get_qdrant_service),
    variant_service: VariantService = Depends(get_variant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Vektorisiert den Suchtext via CLIP und führt Vektorsuche in `archive_images` durch.
    Erkennt zudem automatisch benannte Personen aus `archive_faces` (vollständig über alle Bestände
    ohne 5000er-Scroll-Limit) sowie archivische Metadaten aus SQLite (Signatur, Titel, Urheber,
    Beschreibung) und führt eine transparente Relevanz-Verschmelzung mit sauberer Abgrenzung
    und Paginierung (offset/limit) durch.
    Unterstützt strikte Facettierung nach Import-Chargen (`batch_id`), historischer Zeitleiste
    (`year_from`/`year_to`/`epoch`), Signatur (`signature`), Urheber (`creator`),
    Bistum (`diocese`) und sakralem Baukörper (`building_type`).
    """
    # Direkte Aufrufe außerhalb von FastAPI (z.B. Tests) absichern:
    if hasattr(score_threshold, "default"):
        score_threshold = score_threshold.default
    if hasattr(limit, "default"):
        limit = limit.default or 24
    if hasattr(offset, "default"):
        offset = offset.default or 0
    if hasattr(stack_variants, "default"):
        stack_variants = stack_variants.default if stack_variants.default is not None else True
    if hasattr(batch_id, "default"):
        batch_id = batch_id.default
    if hasattr(year_from, "default"):
        year_from = year_from.default
    if hasattr(year_to, "default"):
        year_to = year_to.default
    if hasattr(epoch, "default"):
        epoch = epoch.default
    if hasattr(signature, "default"):
        signature = signature.default
    if hasattr(creator, "default"):
        creator = creator.default
    if hasattr(diocese, "default"):
        diocese = diocese.default
    if hasattr(building_type, "default"):
        building_type = building_type.default
    if hasattr(q, "default"):
        q = q.default or ""

    # Epochen-Mapping anwenden
    if epoch and epoch.lower() in HISTORICAL_EPOCHS:
        e_from, e_to = HISTORICAL_EPOCHS[epoch.lower()]
        if year_from is None:
            year_from = e_from
        if year_to is None:
            year_to = e_to

    q_clean = (q or "").strip().lower()
    has_facet_filters = bool(batch_id or year_from is not None or year_to is not None or signature or creator or diocese or building_type)

    # Spezialfall: Kein Suchbegriff oder Wildcard '*' (Reines Durchstöbern nach Bestand / Zeitleiste / Facetten)
    if not q_clean or q_clean == "*":
        if not has_facet_filters:
            return []

        # Bilder aus Qdrant archive_images abrufen (mit batch_filter falls vorhanden)
        batch_filter = None
        if batch_id:
            if batch_id == "batch_initial_legacy":
                batch_filter = rest_models.Filter(
                    should=[
                        rest_models.FieldCondition(key="import_id", match=rest_models.MatchValue(value=batch_id)),
                        rest_models.IsEmptyCondition(is_empty=rest_models.PayloadField(key="import_id")),
                        rest_models.IsNullCondition(is_null=rest_models.PayloadField(key="import_id")),
                    ]
                )
            else:
                batch_filter = rest_models.Filter(
                    must=[
                        rest_models.FieldCondition(key="import_id", match=rest_models.MatchValue(value=batch_id))
                    ]
                )

        all_records = []
        next_scroll_offset = None
        max_to_fetch = min(5000, max(300, (offset + limit) * 4))
        while True:
            records, next_scroll_offset = qdrant.client.scroll(
                collection_name=settings.COLLECTION_IMAGES,
                scroll_filter=batch_filter,
                limit=1000,
                offset=next_scroll_offset,
                with_payload=True,
                with_vectors=False,
            )
            all_records.extend(records)
            if not next_scroll_offset or len(all_records) >= max_to_fetch:
                break

        results = []
        for rec in all_records:
            payload = rec.payload or {}
            file_path = payload.get("file_path") or payload.get("image_path", "")
            if not file_path:
                continue
            if is_item_blocked_for_user(file_path, current_user):
                continue
            meta_sq = metadata_db.get_metadata(file_path)
            if not item_matches_facets(
                payload=payload,
                file_path=file_path,
                meta_sq=meta_sq,
                batch_id=batch_id,
                year_from=year_from,
                year_to=year_to,
                signature_filter=signature,
                creator_filter=creator,
                diocese_filter=diocese,
                building_type_filter=building_type,
            ):
                continue

            file_name = payload.get("file_name") or payload.get("filename") or Path(file_path).name
            matched_q_parts = []
            if batch_id:
                matched_q_parts.append(f"Bestand: {batch_id}")
            if year_from is not None or year_to is not None:
                matched_q_parts.append(f"Zeitraum: {year_from or '–'} bis {year_to or '–'}")
            if creator:
                matched_q_parts.append(f"Fotograf: {creator}")
            if signature:
                matched_q_parts.append(f"Signatur: {signature}")
            if diocese:
                matched_q_parts.append(f"Bistum: {diocese}")
            if building_type:
                matched_q_parts.append(f"Baukörper: {building_type}")

            results.append(
                SemanticSearchResult(
                    id=str(rec.id),
                    score=1.0,
                    file_path=file_path,
                    file_name=file_name,
                    title=(meta_sq.get("title") if meta_sq else None) or payload.get("title"),
                    creator=(meta_sq.get("creator") if meta_sq else None) or payload.get("creator"),
                    date=(meta_sq.get("date") if meta_sq else None) or payload.get("date"),
                    signature=(meta_sq.get("signature") if meta_sq else None) or payload.get("signature"),
                    description=(meta_sq.get("description") if meta_sq else None) or payload.get("description"),
                    keywords=payload.get("keywords") or [],
                    persons=sorted(list(payload.get("persons") or [])),
                    match_type="metadata",
                    matched_query=", ".join(matched_q_parts) if matched_q_parts else "Facetten-Filter",
                    iconclass=None,
                    thesaurus_category=None,
                    latitude=(meta_sq.get("latitude") if meta_sq else None) or payload.get("latitude"),
                    longitude=(meta_sq.get("longitude") if meta_sq else None) or payload.get("longitude"),
                    parish_id=(meta_sq.get("parish_id") if meta_sq else None) or payload.get("parish_id"),
                    diocese=(meta_sq.get("diocese") if meta_sq else None) or payload.get("diocese"),
                    deanery=(meta_sq.get("deanery") if meta_sq else None) or payload.get("deanery"),
                    parish=(meta_sq.get("parish") if meta_sq else None) or payload.get("parish"),
                    church_name=(meta_sq.get("church_name") if meta_sq else None) or payload.get("church_name"),
                    building_type=(meta_sq.get("building_type") if meta_sq else None) or payload.get("building_type"),
                )
            )

        # Sortierung: chronologisch nach Jahr falls Zeitleiste aktiv, sonst nach Dateiname
        if year_from is not None or year_to is not None:
            results.sort(
                key=lambda r: (
                    extract_year_from_item(r.date, r.file_path) or 9999,
                    (r.file_name or "").lower(),
                )
            )
        else:
            results.sort(key=lambda r: (r.file_name or "").lower())

        if stack_variants:
            results = variant_service.stack_search_results(results, similarity_threshold=0.92)

        return results[offset : offset + limit]

    q_words = [w for w in re.split(r"[^\w]+", q_clean) if len(w) >= 2]

    # 1. Vollständige Personen-Namenssuche in archive_faces
    matched_person_images: Dict[str, Dict[str, Any]] = {}
    matching_person_labels: Set[str] = set()
    is_exact_person_query: bool = False

    try:
        # Gezielter Filter: Nur Punkte mit nicht-leerem Label abfragen
        labeled_filter = rest_models.Filter(
            must_not=[rest_models.IsEmptyCondition(is_empty=rest_models.PayloadField(key="label"))]
        )
        face_records = []
        next_offset = None
        while True:
            records, next_offset = qdrant.client.scroll(
                collection_name=settings.COLLECTION_FACES,
                scroll_filter=labeled_filter,
                limit=1000,
                offset=next_offset,
                with_payload=True,
                with_vectors=False,
            )
            face_records.extend(records)
            if not next_offset:
                break

        for r in face_records:
            p = r.payload or {}
            if batch_id and not payload_matches_batch(p, batch_id):
                continue
            lbl = p.get("label")
            if not lbl or not isinstance(lbl, str):
                continue
            lbl_clean = lbl.strip()
            lbl_lower = lbl_clean.lower()
            lbl_words = [w for w in re.split(r"[^\w]+", lbl_lower) if len(w) >= 2]

            # Matching Kriterien:
            # - Exakter Treffer: "sabine" == "sabine" -> 1.0
            # - Teilstring / Start: "sabine" in "sabine meier" -> 0.98
            # - Wort-Übereinstimmung -> 0.95
            is_match = False
            match_score = 0.0

            if q_clean == lbl_lower:
                is_match = True
                match_score = 1.0
                is_exact_person_query = True
            elif q_clean in lbl_lower or lbl_lower in q_clean:
                is_match = True
                match_score = 0.98
            elif any(qw in lbl_words or any(qw in lw for lw in lbl_words) for qw in q_words):
                is_match = True
                match_score = 0.95

            if is_match:
                img_path = p.get("file_path") or p.get("image_path")
                if img_path:
                    if is_cluster_blocked_for_user(p.get("cluster_id"), current_user) or is_item_blocked_for_user(img_path, current_user):
                        continue
                    meta_sq = metadata_db.get_metadata(img_path)
                    if not item_matches_facets(
                        payload=p,
                        file_path=img_path,
                        meta_sq=meta_sq,
                        batch_id=batch_id,
                        year_from=year_from,
                        year_to=year_to,
                        signature_filter=signature,
                        creator_filter=creator,
                    ):
                        continue
                    matching_person_labels.add(lbl_clean)
                    if img_path not in matched_person_images:
                        matched_person_images[img_path] = {
                            "labels": {lbl_clean},
                            "score": match_score,
                            "parent_image_id": p.get("parent_image_id"),
                            "match_type": "person",
                            "matched_query": lbl_clean,
                        }
                    else:
                        matched_person_images[img_path]["labels"].add(lbl_clean)
                        if match_score > matched_person_images[img_path]["score"]:
                            matched_person_images[img_path]["score"] = match_score
                            matched_person_images[img_path]["matched_query"] = lbl_clean
    except Exception as e:
        logger.warning("Personen-Suche in archive_faces fehlgeschlagen: %s", e)

    # 1b. Abgleich über relationale SQLite-Cluster
    try:
        sqlite_clusters = metadata_db.search_clusters(q)
        for c in sqlite_clusters:
            c_id = c.get("id")
            c_name = c.get("name")
            if is_cluster_blocked_for_user(c_id, current_user):
                continue
            if c_id and c_name:
                matching_person_labels.add(c_name)
                if q_clean == c_name.strip().lower():
                    is_exact_person_query = True
                c_records, _ = qdrant.client.scroll(
                    collection_name=settings.COLLECTION_FACES,
                    scroll_filter=rest_models.Filter(
                        must=[rest_models.FieldCondition(key="cluster_id", match=rest_models.MatchValue(value=str(c_id)))]
                    ),
                    limit=500,
                    with_payload=True,
                    with_vectors=False,
                )
                for cr in c_records:
                    cp = cr.payload or {}
                    img_path = cp.get("file_path") or cp.get("image_path")
                    if img_path:
                        if is_item_blocked_for_user(img_path, current_user):
                            continue
                        meta_sq = metadata_db.get_metadata(img_path)
                        if not item_matches_facets(
                            payload=cp,
                            file_path=img_path,
                            meta_sq=meta_sq,
                            batch_id=batch_id,
                            year_from=year_from,
                            year_to=year_to,
                            signature_filter=signature,
                            creator_filter=creator,
                        ):
                            continue
                        m_score = 1.0 if is_exact_person_query else 0.98
                        if img_path not in matched_person_images:
                            matched_person_images[img_path] = {
                                "labels": {c_name},
                                "score": m_score,
                                "parent_image_id": cp.get("parent_image_id"),
                                "match_type": "person",
                                "matched_query": c_name,
                            }
                        else:
                            matched_person_images[img_path]["labels"].add(c_name)
                            matched_person_images[img_path]["score"] = max(
                                matched_person_images[img_path]["score"], m_score
                            )
    except Exception as e:
        logger.warning("Clustersuche in SQLite fehlgeschlagen: %s", e)

    # 2. Kirchliche Thesaurus- & Synonym-Erweiterung (Query Expansion nach GND & Iconclass)
    thesaurus_exp = thesaurus_service.expand_query(q)
    expansion_terms = [q]
    thesaurus_canonical = None
    thesaurus_category = None
    thesaurus_iconclass = None
    if thesaurus_exp:
        thesaurus_canonical = thesaurus_exp.get("canonical")
        thesaurus_category = thesaurus_exp.get("category")
        thesaurus_iconclass = thesaurus_exp.get("iconclass")
        expansion_terms = thesaurus_exp.get("expansion_terms") or [q]

    # 3. Volltextsuche in archivischen Metadatenfeldern (SQLite Hybrid Search mit Thesaurus-Synonymen)
    matched_metadata_images: Dict[str, Dict[str, Any]] = {}
    try:
        search_terms = list(dict.fromkeys([q] + expansion_terms[:5]))
        for term in search_terms:
            meta_rows = metadata_db.search_metadata(term, limit=40, import_id=batch_id)
            for row in meta_rows:
                m_path = row.get("file_path")
                if not m_path or m_path in matched_person_images or m_path in matched_metadata_images:
                    continue
                if is_item_blocked_for_user(m_path, current_user):
                    continue
                if not item_matches_facets(
                    payload=row,
                    file_path=m_path,
                    meta_sq=row,
                    batch_id=batch_id,
                    year_from=year_from,
                    year_to=year_to,
                    signature_filter=signature,
                    creator_filter=creator,
                ):
                    continue
                match_field = f"Thesaurus: {term} ({thesaurus_canonical})" if term != q else "Metadaten"
                if row.get("signature") and term.lower() in str(row["signature"]).lower():
                    match_field = f"Signatur: {row['signature']}"
                elif row.get("title") and term.lower() in str(row["title"]).lower():
                    match_field = f"Titel: {row['title']}"
                elif row.get("creator") and term.lower() in str(row["creator"]).lower():
                    match_field = f"Urheber: {row['creator']}"
                elif row.get("description") and term.lower() in str(row["description"]).lower():
                    match_field = f"Beschreibung: {str(row['description'])[:30]}..."
                elif row.get("verso_notes") and term.lower() in str(row["verso_notes"]).lower():
                    match_field = f"Rückseiten-Notiz: {str(row['verso_notes'])[:30]}..."
                elif row.get("ocr_text") and term.lower() in str(row["ocr_text"]).lower():
                    match_field = f"Volltext (OCR): {str(row['ocr_text'])[:30]}..."

                matched_metadata_images[m_path] = {
                    "score": 0.90 if term == q else 0.88,
                    "match_type": "metadata",
                    "matched_query": match_field,
                    "metadata_row": row,
                    "iconclass": thesaurus_iconclass,
                    "thesaurus_category": thesaurus_category,
                }

                # Recto/Verso-Verknüpfung: Rückseiten-Treffer machen Vorderseite auffindbar
                try:
                    from app.services.recto_verso_service import recto_verso_service
                    rv_rel = recto_verso_service.detect_relationship(m_path)
                    if rv_rel and rv_rel.get("role") == "verso" and rv_rel.get("companion_path"):
                        recto_p = rv_rel["companion_path"]
                        if recto_p not in matched_person_images and recto_p not in matched_metadata_images and not is_item_blocked_for_user(recto_p, current_user):
                            recto_row = metadata_db.get_metadata(recto_p) or {
                                "file_path": recto_p,
                                "file_name": rv_rel.get("companion_name"),
                            }
                            matched_metadata_images[recto_p] = {
                                "score": 0.89 if term == q else 0.87,
                                "match_type": "metadata",
                                "matched_query": f"Rückseiten-Fund: {match_field}",
                                "metadata_row": recto_row,
                                "iconclass": thesaurus_iconclass,
                                "thesaurus_category": thesaurus_category,
                            }
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Metadaten-Suche in SQLite fehlgeschlagen: %s", e)

    # 4. CLIP Semantische Vektorsuche (angereichert durch kuratierte kirchliche Prompts)
    effective_clip_threshold = score_threshold if score_threshold is not None else 0.20
    # Genug Kandidaten für Paginierung und Varianten-Stacking abfragen
    fetch_limit = min(600, max(80, (offset + limit) * 3))
    hits = []
    try:
        query_vector = clip_service.embed_text(q)
        if thesaurus_exp:
            query_vector = thesaurus_service.blend_thesaurus_vector(
                query=q,
                primary_vector=query_vector,
                clip_service=clip_service,
                weight=0.25,
            )
        hits = qdrant.search_images(
            query_vector=query_vector,
            limit=fetch_limit,
            score_threshold=effective_clip_threshold if effective_clip_threshold > 0 else None,
            import_id=batch_id,
        )
    except Exception as e:
        logger.warning("CLIP Textvektorisierung fehlgeschlagen: %s", e)

    # Bei exakter Namenssuche (z.B. "Sabine") und vorhandenen Personentreffern:
    # Schwache CLIP-Zufallstreffer (< 0.28) ausblenden, um Relevanz nicht zu verwässern
    if is_exact_person_query and matched_person_images:
        hits = [h for h in hits if h.score >= 0.28]

    results_map: Dict[str, SemanticSearchResult] = {}
    payloads_by_id: Dict[str, Dict[str, Any]] = {}
    payloads_by_path: Dict[str, Dict[str, Any]] = {}

    # Zuerst CLIP-Hits verarbeiten
    for hit in hits:
        payload = hit.payload or {}
        file_path = payload.get("file_path") or payload.get("image_path", "")
        if not file_path:
            continue
        meta_sq = metadata_db.get_metadata(file_path)
        if not item_matches_facets(
            payload=payload,
            file_path=file_path,
            meta_sq=meta_sq,
            batch_id=batch_id,
            year_from=year_from,
            year_to=year_to,
            signature_filter=signature,
            creator_filter=creator,
            diocese_filter=diocese,
            building_type_filter=building_type,
        ):
            continue
        payloads_by_id[str(hit.id)] = payload
        payloads_by_path[file_path] = payload
        file_name = payload.get("file_name") or payload.get("filename") or Path(file_path).name

        score = float(hit.score)
        matched_persons = set(payload.get("persons") or [])
        match_type = "clip"
        matched_query_str = None
        item_iconclass = thesaurus_iconclass
        item_thesaurus_category = thesaurus_category

        # Wurde das Bild zusätzlich durch Personen-Match oder Metadaten gefunden?
        if file_path in matched_person_images:
            p_info = matched_person_images[file_path]
            matched_persons.update(p_info["labels"])
            score = max(score, p_info["score"])
            match_type = "person"
            matched_query_str = p_info.get("matched_query")
        elif file_path in matched_metadata_images:
            m_info = matched_metadata_images[file_path]
            score = max(score, m_info["score"])
            match_type = "metadata"
            matched_query_str = m_info.get("matched_query")
            item_iconclass = m_info.get("iconclass") or item_iconclass

        results_map[file_path] = SemanticSearchResult(
            id=str(hit.id),
            score=round(score, 4),
            file_path=file_path,
            file_name=file_name,
            title=payload.get("title") or (meta_sq.get("title") if meta_sq else None),
            creator=payload.get("creator") or (meta_sq.get("creator") if meta_sq else None),
            date=payload.get("date") or (meta_sq.get("date") if meta_sq else None),
            signature=payload.get("signature") or (meta_sq.get("signature") if meta_sq else None),
            description=payload.get("description") or (meta_sq.get("description") if meta_sq else None),
            keywords=payload.get("keywords") or [],
            persons=sorted(list(matched_persons)),
            match_type=match_type,
            matched_query=matched_query_str,
            iconclass=item_iconclass,
            thesaurus_category=item_thesaurus_category,
            latitude=(meta_sq.get("latitude") if meta_sq else None) or payload.get("latitude"),
            longitude=(meta_sq.get("longitude") if meta_sq else None) or payload.get("longitude"),
            parish_id=(meta_sq.get("parish_id") if meta_sq else None) or payload.get("parish_id"),
            diocese=(meta_sq.get("diocese") if meta_sq else None) or payload.get("diocese"),
            deanery=(meta_sq.get("deanery") if meta_sq else None) or payload.get("deanery"),
            parish=(meta_sq.get("parish") if meta_sq else None) or payload.get("parish"),
            church_name=(meta_sq.get("church_name") if meta_sq else None) or payload.get("church_name"),
            building_type=(meta_sq.get("building_type") if meta_sq else None) or payload.get("building_type"),
        )

    # Fehlende Personen- und Metadaten-Treffer nachladen
    parent_ids_to_fetch = []
    for p_path, p_info in {**matched_person_images, **matched_metadata_images}.items():
        meta_sq = p_info.get("metadata_row") or metadata_db.get_metadata(p_path)
        if not item_matches_facets(
            payload=meta_sq,
            file_path=p_path,
            meta_sq=meta_sq,
            batch_id=batch_id,
            year_from=year_from,
            year_to=year_to,
            signature_filter=signature,
            creator_filter=creator,
        ):
            continue
        if p_path not in results_map:
            pid = p_info.get("parent_image_id")
            if pid:
                parent_ids_to_fetch.append(str(pid))

    if parent_ids_to_fetch:
        try:
            records = qdrant.client.retrieve(
                collection_name=settings.COLLECTION_IMAGES,
                ids=parent_ids_to_fetch,
                with_payload=True,
            )
            for rec in records:
                payloads_by_id[str(rec.id)] = rec.payload or {}
                f_path = (rec.payload or {}).get("file_path") or (rec.payload or {}).get("image_path")
                if f_path:
                    payloads_by_path[f_path] = rec.payload or {}
        except Exception as e:
            logger.warning("Batch-Retrieve von Bild-Payloads fehlgeschlagen: %s", e)

    # Nun noch alle Personen-Treffer hinzufügen, falls CLIP sie nicht in den Top-Hits hatte
    for file_path, p_info in matched_person_images.items():
        if file_path in results_map:
            continue

        parent_id = str(p_info.get("parent_image_id") or "")
        img_payload = payloads_by_id.get(parent_id) or payloads_by_path.get(file_path) or {}

        if not img_payload:
            try:
                rec, _ = qdrant.client.scroll(
                    collection_name=settings.COLLECTION_IMAGES,
                    scroll_filter=rest_models.Filter(
                        should=[
                            rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=file_path)),
                            rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=file_path)),
                        ]
                    ),
                    limit=1,
                    with_payload=True,
                )
                if rec:
                    img_payload = rec[0].payload or {}
                    parent_id = str(rec[0].id)
            except Exception as e:
                logger.warning("Bilddaten für %s konnten nicht geladen werden: %s", file_path, e)

        # Fallback: SQLite
        if not img_payload:
            meta_sq = metadata_db.get_metadata(file_path)
            if meta_sq:
                img_payload = meta_sq

        # Strikte Facettenprüfung
        meta_sq = metadata_db.get_metadata(file_path)
        if not item_matches_facets(
            payload=img_payload,
            file_path=file_path,
            meta_sq=meta_sq,
            batch_id=batch_id,
            year_from=year_from,
            year_to=year_to,
            signature_filter=signature,
            creator_filter=creator,
            diocese_filter=diocese,
            building_type_filter=building_type,
        ):
            continue

        payloads_by_path[file_path] = img_payload

        file_name = img_payload.get("file_name") or img_payload.get("filename") or Path(file_path).name
        all_persons = set(img_payload.get("persons") or [])
        all_persons.update(p_info["labels"])

        fallback_id = parent_id if parent_id else str(uuid.uuid5(UUID_NAMESPACE, Path(file_path).name))
        results_map[file_path] = SemanticSearchResult(
            id=fallback_id,
            score=round(p_info["score"], 4),
            file_path=file_path,
            file_name=file_name,
            title=img_payload.get("title"),
            creator=img_payload.get("creator"),
            date=img_payload.get("date"),
            signature=img_payload.get("signature"),
            description=img_payload.get("description"),
            keywords=img_payload.get("keywords") or [],
            persons=sorted(list(all_persons)),
            match_type="person",
            matched_query=p_info.get("matched_query"),
            iconclass=thesaurus_iconclass,
            thesaurus_category=thesaurus_category,
            latitude=(meta_sq.get("latitude") if meta_sq else None) or img_payload.get("latitude"),
            longitude=(meta_sq.get("longitude") if meta_sq else None) or img_payload.get("longitude"),
            parish_id=(meta_sq.get("parish_id") if meta_sq else None) or img_payload.get("parish_id"),
            diocese=(meta_sq.get("diocese") if meta_sq else None) or img_payload.get("diocese"),
            deanery=(meta_sq.get("deanery") if meta_sq else None) or img_payload.get("deanery"),
            parish=(meta_sq.get("parish") if meta_sq else None) or img_payload.get("parish"),
            church_name=(meta_sq.get("church_name") if meta_sq else None) or img_payload.get("church_name"),
            building_type=(meta_sq.get("building_type") if meta_sq else None) or img_payload.get("building_type"),
        )

    # Nun noch alle reinen Metadaten-Treffer hinzufügen
    for file_path, m_info in matched_metadata_images.items():
        if file_path in results_map:
            continue
        m_row = m_info.get("metadata_row") or {}
        # Strikte Facettenprüfung
        if not item_matches_facets(
            payload=m_row,
            file_path=file_path,
            meta_sq=m_row,
            batch_id=batch_id,
            year_from=year_from,
            year_to=year_to,
            signature_filter=signature,
            creator_filter=creator,
            diocese_filter=diocese,
            building_type_filter=building_type,
        ):
            continue

        fallback_id = str(uuid.uuid5(UUID_NAMESPACE, Path(file_path).name))
        results_map[file_path] = SemanticSearchResult(
            id=fallback_id,
            score=round(m_info["score"], 4),
            file_path=file_path,
            file_name=m_row.get("file_name") or Path(file_path).name,
            title=m_row.get("title"),
            creator=m_row.get("creator"),
            date=m_row.get("date"),
            signature=m_row.get("signature"),
            description=m_row.get("description"),
            keywords=[],
            persons=[],
            match_type="metadata",
            matched_query=m_info.get("matched_query"),
            iconclass=m_info.get("iconclass") or thesaurus_iconclass,
            thesaurus_category=m_info.get("thesaurus_category") or thesaurus_category,
            latitude=m_row.get("latitude"),
            longitude=m_row.get("longitude"),
            parish_id=m_row.get("parish_id"),
            diocese=m_row.get("diocese"),
            deanery=m_row.get("deanery"),
            parish=m_row.get("parish"),
            church_name=m_row.get("church_name"),
            building_type=m_row.get("building_type"),
        )

    # Sortiere nach Score absteigend (oder chronologisch wenn nur Zeitraum aktiv)
    sorted_results = sorted(results_map.values(), key=lambda r: (r.score, r.file_path), reverse=True)

    if q and q.strip():
        q_terms = [t.lower() for t in re.split(r"\s+", q.strip()) if len(t) >= 2]
        if q_terms:
            for item in sorted_results:
                m_row = metadata_db.get_metadata(item.file_path) or payloads_by_path.get(item.file_path) or {}
                for field_key, label in (
                    ("verso_notes", "Rückseiten-Notiz"),
                    ("ocr_text", "OCR-Volltext"),
                    ("description", "Beschreibung"),
                ):
                    raw_txt = m_row.get(field_key)
                    if not raw_txt:
                        continue
                    txt = re.sub(r"\s+", " ", str(raw_txt)).strip()
                    lower_txt = txt.lower()
                    hit_pos = -1
                    for term in q_terms:
                        pos = lower_txt.find(term)
                        if pos != -1:
                            hit_pos = pos
                            break
                    if hit_pos != -1:
                        start = max(0, hit_pos - 45)
                        end = min(len(txt), hit_pos + 85)
                        prefix = "…" if start > 0 else ""
                        suffix = "…" if end < len(txt) else ""
                        item.text_snippet = f"{prefix}{txt[start:end]}{suffix}"
                        item.snippet_source = label
                        break

    # Wenn Facetten aktiv sind, strikte Sicherheitsfilterung
    if batch_id or year_from is not None or year_to is not None or signature or creator or diocese or building_type:
        sorted_results = [
            r for r in sorted_results
            if item_matches_facets(
                payload=payloads_by_path.get(r.file_path) or {},
                file_path=r.file_path,
                meta_sq=metadata_db.get_metadata(r.file_path),
                batch_id=batch_id,
                year_from=year_from,
                year_to=year_to,
                signature_filter=signature,
                creator_filter=creator,
                diocese_filter=diocese,
                building_type_filter=building_type,
            )
        ]

    # KDG § 29: Gesperrte Bilder vor Varianten-Stacking für Lesesaal-Gäste ausfiltern
    if is_viewer_only(current_user):
        sorted_results = [
            r for r in sorted_results
            if not is_item_blocked_for_user(r.file_path, current_user)
        ]

    # Varianten und Duplikate optional zu Bildstapeln zusammenfassen
    if stack_variants:
        sorted_results = variant_service.stack_search_results(sorted_results, similarity_threshold=0.92)

    # Paginierung: Schneide anhand von offset und limit ab
    return sorted_results[offset : offset + limit]


@router.api_route("/search/faces/by-image", methods=["GET", "POST"], response_model=List[FaceSearchResult])
async def search_faces_by_image(
    file: Optional[UploadFile] = File(None, description="Hochgeladene Bilddatei oder Porträtausschnitt"),
    image_path: Optional[str] = Query(None, description="Alternativ: Pfad zu einer lokalen Bilddatei"),
    limit: int = Query(default=10, ge=1, le=50, description="Maximale Anzahl an Treffern"),
    score_threshold: Optional[float] = Query(default=None, ge=-1.0, le=1.0, description="Mindest-Score"),
    curator: User = Depends(require_curator),
    face_service: FaceService = Depends(get_face_service),
    qdrant: QdrantService = Depends(get_qdrant_service),
):
    """
    Nimmt ein hochgeladenes Bild oder einen Crop, extrahiert das Gesicht
    und sucht die ähnlichsten Gesichter in `archive_faces`.
    Unterstützt sowohl POST (Multipart File Upload) als auch GET.
    """
    if file is not None:
        try:
            content = await file.read()
            img = Image.open(io.BytesIO(content))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Ungültige Bilddatei: {str(e)}")
    elif image_path:
        path = validate_safe_image_path(image_path)
        try:
            img = Image.open(path)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Fehler beim Öffnen des Bildes: {str(e)}")
    else:
        raise HTTPException(
            status_code=400,
            detail="Bitte übergeben Sie eine Datei im Multipart-Body oder den Parameter 'image_path'.",
        )

    detected_faces = face_service.extract_faces(img)
    if not detected_faces:
        raise HTTPException(
            status_code=404,
            detail="Auf dem übergebenen Bild konnte kein Gesicht erkannt werden.",
        )

    # Gesicht mit der höchsten Konfidenz auswählen
    best_face = max(detected_faces, key=lambda f: f["det_score"])
    face_vector = best_face["embedding"]

    hits = qdrant.search_faces(
        query_vector=face_vector,
        limit=limit,
        score_threshold=score_threshold,
    )

    results = []
    for hit in hits:
        payload = hit.payload or {}
        hit_path = payload.get("file_path") or payload.get("image_path", "")
        hit_cluster_id = payload.get("cluster_id")
        if is_viewer_only(current_user):
            if is_item_blocked_for_user(hit_path, current_user) or is_cluster_blocked_for_user(hit_cluster_id, current_user):
                continue
        orig_w = payload.get("orig_width")
        orig_h = payload.get("orig_height")
        bbox = payload.get("bbox", [0, 0, 0, 0])
        bbox_pct = payload.get("bbox_percent")
        if not bbox_pct and orig_w and orig_h and bbox and len(bbox) == 4:
            x1, y1, x2, y2 = bbox
            bbox_pct = {
                "left": round((x1 / orig_w) * 100, 4),
                "top": round((y1 / orig_h) * 100, 4),
                "width": round(((x2 - x1) / orig_w) * 100, 4),
                "height": round(((y2 - y1) / orig_h) * 100, 4),
            }

        results.append(
            FaceSearchResult(
                id=str(hit.id),
                score=hit.score,
                file_path=hit_path,
                bbox=bbox,
                bbox_percent=bbox_pct,
                orig_width=orig_w,
                orig_height=orig_h,
                det_score=payload.get("det_score", 1.0),
                cluster_id=hit_cluster_id,
                label=payload.get("label"),
            )
        )
    return results


@router.get("/faces/clusters", response_model=List[ClusterResponse])
def get_clusters(
    include_preview: bool = Query(default=True, description="Vorschaubild-Pfad erzeugen"),
    include_faces: bool = Query(default=False, description="Vollständige Gesichterliste pro Cluster beilegen (Standard: False für ultraschnelles Laden)"),
    clustering_service: ClusteringService = Depends(get_clustering_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Gibt alle gefundenen Personen-Cluster zurück (inkl. Vorschaubild-URLs).
    Standardmäßig wird include_faces=False genutzt, damit auch bei 10.000+ Gesichtern
    die Übersicht in Bruchteilen einer Sekunde lädt.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        return []
    clusters = clustering_service.get_clusters(include_preview=include_preview, include_faces=include_faces)
    if is_viewer_only(current_user):
        # KDG § 11 & § 29: Lesesaal-Gäste sehen nur namentlich erschlossene/kuratierte Personen-Cluster
        # und keine Personen mit aktivem Sperrvermerk oder laufender Schutzfrist
        now_iso = datetime.now().isoformat()
        def _is_accessible(c):
            if isinstance(c, dict):
                is_bl = c.get("is_blocked")
                embargo = c.get("embargo_until")
                name = c.get("label") or c.get("name")
            else:
                is_bl = getattr(c, "is_blocked", False)
                embargo = getattr(c, "embargo_until", None)
                name = getattr(c, "label", None) or getattr(c, "name", None)

            if is_bl:
                return False
            if embargo and str(embargo) > now_iso:
                return False
            return bool(name and not str(name).startswith("Person #"))

        clusters = [c for c in clusters if _is_accessible(c)]
    return clusters


@router.get("/faces/clusters/{cluster_id}/preview")
def get_cluster_preview(
    cluster_id: str,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert das gecropte Vorschaubild (JPEG) des Personen-Clusters mit Caching-Headern.
    Ermöglicht dem Browser asynchrones, schnelles Nachladen der Gesichter.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(status_code=403, detail="Biometrische Gesichtserkennung ist deaktiviert.")

    if is_viewer_only(current_user) and metadata_db.is_cluster_blocked(cluster_id):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Für diese Person besteht ein archivischer Schutzvermerk (KDG § 29 / Schutzfrist).",
        )

    image_bytes = clustering_service.get_cluster_preview_bytes(cluster_id)
    if not image_bytes:
        raise HTTPException(status_code=404, detail=f"Kein Vorschaubild für Cluster '{cluster_id}' gefunden.")

    if image_bytes.startswith(b"<svg") or b"<svg" in image_bytes[:30]:
        media_type = "image/svg+xml"
        cache_header = "no-cache, no-store, must-revalidate"
    elif image_bytes.startswith(b"RIFF"):
        media_type = "image/webp"
        cache_header = "public, max-age=86400"
    else:
        media_type = "image/jpeg"
        cache_header = "public, max-age=86400"

    return Response(
        content=image_bytes,
        media_type=media_type,
        headers={
            "Cache-Control": cache_header,
        },
    )


@router.get("/faces/clusters/{cluster_id}", response_model=ClusterResponse)
def get_cluster_details(
    cluster_id: str,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert die Detailinformationen inklusive aller zugeordneten Gesichter und Bildpfade
    für ein einzelnes Personen-Cluster on-demand.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(status_code=403, detail="Biometrische Gesichtserkennung ist deaktiviert.")

    if is_viewer_only(current_user) and metadata_db.is_cluster_blocked(cluster_id):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Für diese Person besteht ein archivischer Schutzvermerk (KDG § 29 / Schutzfrist).",
        )

    cluster = clustering_service.get_cluster_details(cluster_id)
    if not cluster:
        raise HTTPException(status_code=404, detail=f"Cluster '{cluster_id}' nicht gefunden.")
    return cluster



@router.post("/faces/clusters/{cluster_id}/label")
def label_cluster(
    cluster_id: str,
    request: Optional[ClusterLabelRequest] = None,
    label: Optional[str] = Query(None, description="Alternativer Query-Parameter für das Label"),
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Weist einem Personen-Cluster einen Klarnamen zu (z. B. 'Bischof Müller').
    Aktualisiert alle Gesichts-Punkte dieses Clusters in Qdrant.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false)."
        )

    final_label = None
    if request and request.label:
        final_label = request.label
    elif label:
        final_label = label

    if not final_label or not final_label.strip():
        raise HTTPException(status_code=400, detail="Ein nicht-leerer Klarname (Label) muss angegeben werden.")

    curator_name = curator.username if curator and hasattr(curator, "username") else "curator"
    updated_count = clustering_service.label_cluster(
        cluster_id=cluster_id,
        label=final_label.strip(),
        labeled_by=curator_name,
    )
    if updated_count == 0:
        raise HTTPException(status_code=404, detail=f"Kein Gesicht mit cluster_id '{cluster_id}' gefunden.")

    # In SQLite-Cluster-Tabelle spiegeln
    try:
        from app.services.metadata_db import metadata_db
        metadata_db.upsert_cluster(
            cluster_id=cluster_id,
            name=final_label.strip(),
            preview_image=f"/faces/clusters/{cluster_id}/preview",
            labeled_at=datetime.now().isoformat(),
            labeled_by=curator_name,
            curation_status="VERIFIED",
        )
        metadata_db.add_audit_log(
            action="RENAME_CLUSTER",
            target_type="CLUSTER",
            target_id=cluster_id,
            details={"new_label": final_label.strip(), "updated_faces": updated_count, "labeled_by": curator_name},
            operator=curator_name,
        )
    except Exception as e:
        logger.warning("Konnte Cluster nicht in SQLite speichern: %s", e)

    return {
        "status": "success",
        "cluster_id": cluster_id,
        "label": final_label.strip(),
        "labeled_by": curator_name,
        "updated_faces": updated_count,
    }


class FaceLabelRequest(BaseModel):
    label: str = Field(..., min_length=1, description="Klarname der Person, z. B. 'Bischof Müller'")


@router.post("/faces/{face_id}/label")
def label_single_face(
    face_id: str,
    request: FaceLabelRequest,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Weist einem einzelnen Gesicht einen Klarnamen zu.
    Falls das Gesicht einem Cluster angehört, wird das Cluster benannt.
    Andernfalls wird ein neues Cluster für diese Einzelperson angelegt.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert."
        )
    try:
        curator_name = curator.username if curator and hasattr(curator, "username") else "curator"
        res = clustering_service.label_face(
            face_id=face_id,
            label=request.label,
            labeled_by=curator_name,
        )
        metadata_db.add_audit_log(
            action="LABEL_FACE",
            target_type="FACE",
            target_id=face_id,
            details={"label": request.label.strip(), "labeled_by": curator_name},
            operator=curator_name,
        )
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Fehler beim Benennen des Gesichts %s: %s", face_id, e)
        raise HTTPException(status_code=500, detail=f"Interner Fehler beim Speichern des Personen-Namens: {e}")


class FaceCurationStatusRequest(BaseModel):
    status: str = Field(..., description="Kuratorischer Status: 'VERIFIED' (geprüft/bestätigt) oder 'KI_AUTO' (automatisch erkannt)", json_schema_extra={"example": "VERIFIED"})


@router.post("/faces/{face_id}/curation-status")
def update_face_curation_status(
    face_id: str,
    request: FaceCurationStatusRequest,
    qdrant: QdrantService = Depends(get_qdrant_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Aktualisiert den kuratorischen Status eines Gesichts ('VERIFIED' oder 'KI_AUTO') in Qdrant
    und stößt die Aktualisierung des Adobe XMP-Sidecars (inkl. MWG-Regionen) an.
    """
    new_status = request.status.strip().upper()
    if new_status not in ("VERIFIED", "KI_AUTO"):
        raise HTTPException(
            status_code=400,
            detail="Ungültiger kuratorischer Status. Gültige Werte sind 'VERIFIED' oder 'KI_AUTO'."
        )

    records, _ = qdrant.client.scroll(
        collection_name=settings.COLLECTION_FACES,
        scroll_filter=rest_models.Filter(
            must=[rest_models.HasIdCondition(has_id=[face_id])]
        ),
        limit=1,
        with_payload=True,
    )
    if not records:
        raise HTTPException(status_code=404, detail=f"Gesichtspunkt '{face_id}' nicht gefunden.")

    qdrant.client.set_payload(
        collection_name=settings.COLLECTION_FACES,
        payload={"curation_status": new_status},
        points=[face_id],
    )

    metadata_db.add_audit_log(
        action="UPDATE_FACE_CURATION_STATUS",
        target_type="FACE",
        target_id=face_id,
        details={"curation_status": new_status},
        operator=curator.username if curator else "curator",
    )

    try:
        payload = records[0].payload or {}
        img_path = payload.get("file_path") or payload.get("image_path")
        if img_path:
            from app.services.xmp_service import xmp_service
            xmp_service.write_sidecar(image_path=img_path)
    except Exception as xmp_err:
        logger.debug("Automatisches XMP-Sidecar Update übersprungen: %s", xmp_err)

    return {
        "status": "success",
        "face_id": face_id,
        "curation_status": new_status,
    }


class ClusterNotesRequest(BaseModel):
    notes: str


@router.post("/faces/clusters/{cluster_id}/notes")
def update_cluster_notes(
    cluster_id: str,
    request: ClusterNotesRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """Speichert archivalische Notizen zu einem Personen-Cluster in der SQLite-Datenbank."""
    from app.services.metadata_db import metadata_db
    res = metadata_db.upsert_cluster(cluster_id=cluster_id, notes=request.notes)
    return {"status": "success", "cluster": res}


@router.post("/faces/clusters/{cluster_id}/protection")
def update_cluster_protection(
    cluster_id: str,
    request: PersonProtectionRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """
    Setzt oder modifiziert einen archivischen KDG-Sperrvermerk für ein Personen-Cluster (§ 29 KDG / Schutzfristen lebender Personen).
    """
    from app.services.metadata_db import metadata_db
    res = metadata_db.set_cluster_protection(
        cluster_id=cluster_id,
        is_blocked=request.is_blocked,
        embargo_until=request.embargo_until,
        protection_reason=request.protection_reason,
        privacy_status=request.privacy_status,
        operator=curator.username if curator else "local_curator",
    )
    return {"status": "success", "protection": res}


@router.post("/faces/clusters/{cluster_id}/purge-biometrics")
def purge_cluster_biometrics(
    cluster_id: str,
    reason: str = Query(default="Widerspruch gegen biometrische Verarbeitung (KDG § 23 / DSGVO Art. 21)", description="Rechtliche Begründung"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    admin: Optional[User] = Depends(require_admin),
):
    """
    Löscht alle biometrischen Gesichtsvektoren einer Person aus Qdrant (KDG § 23 Widerspruch),
    während die historischen Archivbilder im Bestand erhalten bleiben.
    Protokolliert das Löschbegehren revisionssicher im KDG-Audit-Log.
    """
    from app.services.metadata_db import metadata_db
    cl = metadata_db.get_cluster(cluster_id) or {}
    c_norm = f"cluster_{cluster_id}" if not str(cluster_id).startswith("cluster_") else str(cluster_id)
    filter_selector = rest_models.Filter(
        must=[
            rest_models.FieldCondition(
                key="cluster_id",
                match=rest_models.MatchValue(value=c_norm),
            )
        ]
    )

    try:
        points, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=filter_selector,
            limit=5000,
            with_payload=True,
            with_vectors=False,
        )
        face_ids = [str(p.id) for p in points]
        purged_crops = 0
        for pt in points:
            payload = getattr(pt, "payload", None) or {}
            fp = payload.get("file_path") or payload.get("image_path")
            bbox = payload.get("bbox")
            if fp and bbox:
                purged_crops += thumbnail_service.delete_face_crop_cache(Path(fp), bbox)
        if face_ids:
            qdrant.client.delete(
                collection_name=settings.COLLECTION_FACES,
                points_selector=rest_models.PointIdsList(points=face_ids),
            )
    except Exception as q_err:
        logger.warning("Fehler beim Löschen der Face-Vektoren aus Qdrant für Cluster %s: %s", cluster_id, q_err)
        face_ids = []
        purged_crops = 0

    metadata_db.upsert_cluster(
        cluster_id=cluster_id,
        face_count=0,
        is_blocked=True,
        protection_reason=reason,
        privacy_status="BLOCKED",
    )

    metadata_db.record_deaccession_log(
        target_type="CLUSTER",
        target_id=cluster_id,
        reason=reason,
        operator=admin.username if admin else "local_admin",
        extra_details={
            "purged_face_vectors": len(face_ids),
            "purged_cached_crops": purged_crops,
            "cluster_label": cl.get("name"),
            "action": "PURGE_BIOMETRICS_KDG_23",
        },
    )

    return {
        "status": "success",
        "cluster_id": cluster_id,
        "purged_vectors_count": len(face_ids),
        "purged_cached_crops": purged_crops,
        "reason": reason,
    }


@router.post("/faces/clusters/merge")
def merge_clusters(
    request: ClusterMergeRequest,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Führt zwei Personen-Cluster zusammen (z. B. bei Altersunterschieden oder veränderten Lichtverhältnissen).
    Alle Gesichter des Quell-Clusters werden in das Ziel-Cluster integriert.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false)."
        )

    if request.source_cluster_id == request.target_cluster_id:
        raise HTTPException(status_code=400, detail="Quell- und Ziel-Cluster dürfen nicht identisch sein.")

    result = clustering_service.merge_clusters(
        source_cluster_id=request.source_cluster_id,
        target_cluster_id=request.target_cluster_id,
        target_label=request.target_label,
    )

    if result.get("status") == "not_found" or result.get("merged_count", 0) == 0:
        raise HTTPException(status_code=404, detail=f"Keine Gesichter im Quell-Cluster '{request.source_cluster_id}' gefunden.")

    metadata_db.add_audit_log(
        action="MERGE_CLUSTERS",
        target_type="CLUSTER",
        target_id=request.source_cluster_id,
        details={
            "target_cluster_id": request.target_cluster_id,
            "target_label": request.target_label,
            "merged_count": result.get("merged_count", 0),
        },
        operator=curator.username if curator else "curator",
    )

    return result


@router.post("/faces/{face_id}/remove-from-cluster")
def remove_face_from_cluster(
    face_id: str,
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Entfernt ein fälschlicherweise zugeordnetes Gesicht aus seinem Cluster ('Nicht diese Person').
    Setzt cluster_id und label auf None und bereinigt die Personen-Liste des Elternbildes.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false)."
        )

    success = clustering_service.remove_face_from_cluster(face_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Gesichtspunkt '{face_id}' nicht gefunden.")

    metadata_db.add_audit_log(
        action="REMOVE_FROM_CLUSTER",
        target_type="FACE",
        target_id=face_id,
        details={"reason": "Nicht diese Person"},
        operator=curator.username if curator else "curator",
    )

    return {
        "status": "success",
        "face_id": face_id,
        "message": "Gesicht erfolgreich aus Cluster entfernt.",
    }


@router.post("/faces/clusters/run", response_model=ClusteringRunResponse)
def trigger_clustering(
    eps: float = Query(default=0.35, ge=0.01, le=1.0, description="DBSCAN Epsilon (Cosine-Distanz, 0.35 für hohe Präzision)"),
    min_samples: int = Query(default=2, ge=1, description="Mindestanzahl Gesichter pro Cluster"),
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Führt das DBSCAN-Clustering (eps=0.35, min_samples=2, metric='cosine')
    für alle Gesichter in `archive_faces` aus und aktualisiert die `cluster_id` in Qdrant.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false)."
        )

    result = clustering_service.run_clustering(eps=eps, min_samples=min_samples)
    return result


@router.post("/faces/clusters/sync-labels")
def sync_cluster_labels(
    clustering_service: ClusteringService = Depends(get_clustering_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Gleicht die Personen-Namen in SQLite exakt mit den in Qdrant gespeicherten Gesichts-Labels ab.
    Beseitigt eventuelle Inkonsistenzen und veraltete Namen nach Cluster-Neuberechnungen.
    """
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert."
        )
    return clustering_service.sync_cluster_labels_with_qdrant()


@router.get("/images/serve")
def serve_image(
    path: str = Query(..., description="Lokaler Dateipfad des Archivbildes"),
    max_dim: Optional[int] = Query(default=None, description="Optional: Maximale Kantenlänge für schnelle Vorschau"),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert ein Bild aus dem lokalen Archiv-Dateisystem sicher aus.
    Berücksichtigt revisionssichere virtuelle Drehungen (Bitstream Preservation),
    konvertiert TIFF/CMYK automatisch in WebP/JPEG und nutzt den schnellen Thumbnail-Cache.
    """
    file_path = validate_safe_image_path(path)
    ensure_item_accessible(str(file_path.resolve()), current_user)
    suffix = file_path.suffix.lower()

    # Virtuelle Drehung aus Metadaten auslesen
    virtual_rotation = 0
    try:
        from app.services.metadata_db import metadata_db
        es = metadata_db.get_edit_settings(str(file_path.resolve()))
        if es and es.get("rotation"):
            virtual_rotation = int(es["rotation"]) % 360
    except Exception:
        pass

    # Wenn TIFF, Skalierung ODER virtuelle Drehung vorliegt, über Thumbnail-Cache ausliefern (Master bleibt 100% unverändert!)
    use_watermark = is_viewer_only(current_user) and getattr(settings, "VIEWER_WATERMARK_ENABLED", False)

    if suffix in [".tif", ".tiff"] or max_dim is not None or virtual_rotation != 0 or use_watermark:
        dim = max_dim if max_dim is not None else 2560
        try:
            thumb_bytes = thumbnail_service.get_or_create_thumbnail(file_path, max_dim=dim, rotation=virtual_rotation)
            if use_watermark:
                from app.services.image_transform_service import image_transform_service
                with Image.open(io.BytesIO(thumb_bytes)) as wm_src:
                    wm_img = image_transform_service.apply_viewer_watermark(wm_src)
                    wm_buf = io.BytesIO()
                    wm_img.save(wm_buf, format="JPEG", quality=88, optimize=True)
                    thumb_bytes = wm_buf.getvalue()
            media_type = "image/webp" if thumb_bytes.startswith(b"RIFF") else "image/jpeg"
            return Response(
                content=thumb_bytes,
                media_type=media_type,
                headers={"Cache-Control": "private, max-age=3600" if use_watermark else "public, max-age=86400"},
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Fehler beim Aufbereiten des Bildes: {e}")

    media_type = "image/jpeg"
    if suffix == ".png":
        media_type = "image/png"
    elif suffix == ".webp":
        media_type = "image/webp"

    return FileResponse(path=file_path, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@router.post("/images/rotate")
def rotate_image(
    req: RotateImageRequest,
    rotation_service = Depends(get_image_rotation_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Dreht ein Bild:
    - Standard: Revisionssichere virtuelle Drehung via SQLite/Qdrant edit_settings (Bitstream Preservation: Master bleibt 100% unverändert).
    - Bei virtual=False: Physische verlustfreie DCT-Transposition (nur Admin + explizites Opt-In).
    """
    if not req.virtual:
        if not curator or curator.role != Role.ADMIN:
            raise HTTPException(
                status_code=403,
                detail="Physische Master-Rotation (virtual=False) ist nur für Administratoren zulässig.",
            )
        if getattr(settings, "ARCHIVE_READ_ONLY_MASTERS", True) or not getattr(settings, "ALLOW_PHYSICAL_MASTER_ROTATION", False):
            raise HTTPException(
                status_code=403,
                detail="Archiv-Schreibschutz aktiv: Physische Master-Rotation erfordert ARCHIVE_READ_ONLY_MASTERS=false und ALLOW_PHYSICAL_MASTER_ROTATION=true.",
            )

    file_path = validate_safe_image_path(req.path)
    try:
        result = rotation_service.rotate_image(file_path=file_path, angle=req.angle, virtual=req.virtual)
        metadata_db.add_audit_log(
            action="ROTATE_IMAGE",
            target_type="IMAGE",
            target_id=str(file_path),
            details={"angle": req.angle, "virtual": req.virtual, "method": result.get("rotation_method")},
            operator=curator.username if curator else "curator",
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Fehler beim Drehen des Bildes (%s): %s", req.path, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Fehler beim Drehen des Bildes: {e}")


@router.get("/images/details")
def get_image_details(
    path: str = Query(..., description="Lokaler Dateipfad des Archivbildes"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Gibt Metadaten und alle in diesem Bild erkannten Gesichter (inkl. Bounding Boxes und Cluster-Infos) zurück.
    """
    file_path = validate_safe_image_path(path)
    ensure_item_accessible(str(file_path.resolve()), current_user)

    try:
        with Image.open(file_path) as raw_img:
            img = ImageOps.exif_transpose(raw_img)
            width, height = img.size
    except Exception:
        width, height = 0, 0

    abs_path_str = str(file_path.resolve())
    raw_path_str = str(file_path)
    import urllib.parse
    unquoted_abs_path = urllib.parse.unquote(abs_path_str)
    unquoted_raw_path = urllib.parse.unquote(raw_path_str)

    # 1. Pfad-Varianten für die Suche vorbereiten
    path_variants = {abs_path_str, raw_path_str, unquoted_abs_path, unquoted_raw_path}
    img_filter_should = []
    for pv in path_variants:
        img_filter_should.append(rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=pv)))
        img_filter_should.append(rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=pv)))

    # 2. Datensatz in archive_images abfragen (ermittelt auch deterministische parent_image_id)
    img_records = None
    try:
        img_records, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_IMAGES,
            scroll_filter=rest_models.Filter(should=img_filter_should),
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
    except Exception as e:
        logger.warning("Abfrage archive_images für %s fehlgeschlagen: %s", abs_path_str, e)

    parent_image_id = str(img_records[0].id) if (img_records and len(img_records) > 0) else None

    # 3. Gesichter aus archive_faces abfragen (nach parent_image_id und allen Pfadvarianten)
    face_filter_should = list(img_filter_should)
    if parent_image_id:
        face_filter_should.append(
            rest_models.FieldCondition(key="parent_image_id", match=rest_models.MatchValue(value=parent_image_id))
        )

    face_records = []
    try:
        face_records, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(should=face_filter_should),
            limit=200,
            with_payload=True,
            with_vectors=False,
        )
    except Exception as e:
        logger.warning("Abfrage archive_faces für %s fehlgeschlagen: %s", abs_path_str, e)

    faces = []
    for r in face_records:
        p = r.payload or {}
        orig_w = p.get("orig_width") or width
        orig_h = p.get("orig_height") or height
        bbox = p.get("bbox", [])
        bbox_pct = p.get("bbox_percent")
        if not bbox_pct and orig_w and orig_h and bbox and len(bbox) == 4:
            x1, y1, x2, y2 = bbox
            bbox_pct = {
                "left": round((x1 / orig_w) * 100, 4),
                "top": round((y1 / orig_h) * 100, 4),
                "width": round(((x2 - x1) / orig_w) * 100, 4),
                "height": round(((y2 - y1) / orig_h) * 100, 4),
            }

        cluster_id = p.get("cluster_id")
        label = p.get("label")
        if not label and cluster_id:
            try:
                c_info = metadata_db.get_cluster(cluster_id)
                if c_info and c_info.get("name"):
                    label = c_info.get("name")
            except Exception:
                pass

        faces.append({
            "face_id": str(r.id),
            "bbox": bbox,
            "bbox_percent": bbox_pct,
            "orig_width": orig_w,
            "orig_height": orig_h,
            "det_score": p.get("det_score", 1.0),
            "cluster_id": cluster_id,
            "label": label,
            "curation_status": p.get("curation_status") or ("VERIFIED" if label else "KI_AUTO"),
        })

    # KDG § 11 / § 29 / DSGVO Art. 9: Lesesaal-Gäste sehen nur archivisch verifizierte, ungesperrte Gesichtsidentitäten
    if is_viewer_only(current_user):
        faces = [
            f for f in faces
            if f.get("curation_status") == "VERIFIED"
            and not is_cluster_blocked_for_user(f.get("cluster_id"), current_user)
        ]

    # Metadaten: Zuerst in relationaler SQLite-Datenbank nachschlagen
    metadata: Dict[str, Any] = {}
    db_meta = None
    try:
        db_meta = metadata_db.get_metadata(abs_path_str)
        if not db_meta and unquoted_abs_path != abs_path_str:
            db_meta = metadata_db.get_metadata(unquoted_abs_path)
        if db_meta:
            metadata = {
                "title": db_meta.get("title"),
                "signature": db_meta.get("signature"),
                "date": db_meta.get("date"),
                "creator": db_meta.get("creator"),
                "description": db_meta.get("description"),
                "keywords": db_meta.get("keywords") or [],
                "persons": db_meta.get("persons") or [],
                "fixity_status": db_meta.get("fixity_status") or "OK",
                "sha256": db_meta.get("sha256"),
                "last_fixity_check": db_meta.get("last_fixity_check"),
                "latitude": db_meta.get("latitude"),
                "longitude": db_meta.get("longitude"),
                "parish_id": db_meta.get("parish_id"),
                "diocese": db_meta.get("diocese"),
                "deanery": db_meta.get("deanery"),
                "parish": db_meta.get("parish"),
                "church_name": db_meta.get("church_name"),
                "building_type": db_meta.get("building_type"),
                "preservation_level": db_meta.get("preservation_level") or "I",
                "condition_notes": db_meta.get("condition_notes"),
                "carrier_type": db_meta.get("carrier_type"),
                "is_blocked": bool(db_meta.get("is_blocked", 0)),
                "embargo_until": db_meta.get("embargo_until"),
                "protection_reason": db_meta.get("protection_reason"),
                "access_status": db_meta.get("access_status") or "PUBLIC",
                "source": "sqlite",
            }
    except Exception as e:
        logger.warning("SQLite Metadaten-Abfrage fehlgeschlagen: %s", e)

    # Falls nicht in SQLite vorhanden: Aus Qdrant abrufen
    if not metadata or not any(metadata.values()):
        if img_records and img_records[0].payload:
            payload = img_records[0].payload
            metadata = payload.get("metadata") or {
                "title": payload.get("title"),
                "creator": payload.get("creator"),
                "date": payload.get("date"),
                "description": payload.get("description"),
                "signature": payload.get("signature"),
                "copyright": payload.get("copyright"),
                "keywords": payload.get("keywords", []),
            }

    # Fallback: Direkt aus Datei und eventuellen Sidecars extrahieren
    if not metadata or not any(metadata.values()):
        metadata = metadata_service.extract_metadata(file_path)

    edit_settings = None
    if db_meta and db_meta.get("edit_settings"):
        edit_settings = db_meta.get("edit_settings")
    elif img_records and img_records[0].payload:
        edit_settings = img_records[0].payload.get("edit_settings")

    # OCR-Text & Zweiblatt (Recto/Verso) Daten abrufen
    ocr_text = None
    if db_meta and db_meta.get("ocr_text"):
        ocr_text = db_meta.get("ocr_text")
    else:
        ocr_text = metadata_db.get_ocr_text(abs_path_str)
        if not ocr_text and unquoted_abs_path != abs_path_str:
            ocr_text = metadata_db.get_ocr_text(unquoted_abs_path)
    if not ocr_text and img_records and img_records[0].payload:
        ocr_text = img_records[0].payload.get("ocr_text")

    from app.services.recto_verso_service import recto_verso_service
    two_sided = recto_verso_service.get_two_sided_info(abs_path_str)

    return {
        "file_path": abs_path_str,
        "file_name": file_path.name,
        "width": width,
        "height": height,
        "faces": faces,
        "metadata": metadata,
        "edit_settings": edit_settings or {},
        "ocr_text": ocr_text or "",
        "two_sided": two_sided,
    }



class ImageMetadataUpdateRequest(BaseModel):
    path: str
    title: Optional[str] = None
    signature: Optional[str] = None
    date: Optional[str] = None
    creator: Optional[str] = None
    description: Optional[str] = None
    persons: Optional[List[str]] = None


@router.post("/images/metadata")
def update_image_metadata(
    data: ImageMetadataUpdateRequest,
    qdrant: QdrantService = Depends(get_qdrant_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Speichert archivische Metadaten (Signatur, Titel, Datum, Urheber, Notizen, Personen)
    transaktionssicher in SQLite, synchronisiert den Qdrant-Vektorpayload
    und aktualisiert das Adobe XMP-Sidecar.
    """
    file_path = validate_safe_image_path(data.path)
    abs_path_str = str(file_path.resolve())

    # 1. In SQLite transaktionssicher speichern
    from app.services.metadata_db import metadata_db
    saved = metadata_db.upsert_metadata(
        file_path=abs_path_str,
        file_name=file_path.name,
        signature=data.signature,
        title=data.title,
        date=data.date,
        creator=data.creator,
        description=data.description,
        persons=data.persons,
    )
    metadata_db.add_audit_log(
        action="UPDATE_METADATA",
        target_type="IMAGE",
        target_id=abs_path_str,
        details={
            "title": data.title,
            "signature": data.signature,
            "creator": data.creator,
            "date": data.date,
        },
        operator=curator.username if curator else "local_archivist",
    )

    # 2. In Qdrant synchronisieren (Volltext- / Semantiksuche)
    records = []
    try:
        records, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_IMAGES,
            scroll_filter=rest_models.Filter(
                should=[
                    rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=abs_path_str)),
                    rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=abs_path_str)),
                ]
            ),
            limit=1,
            with_payload=True
        )
        if records:
            point_id = records[0].id
            payload_updates = {
                "title": data.title,
                "signature": data.signature,
                "date": data.date,
                "creator": data.creator,
                "description": data.description,
            }
            if data.persons is not None:
                payload_updates["persons"] = data.persons
            qdrant.client.set_payload(
                collection_name=settings.COLLECTION_IMAGES,
                payload=payload_updates,
                points=[point_id],
            )
    except Exception as e:
        logger.warning("Konnte Qdrant-Payload nicht synchronisieren: %s", e)

    # 3. XMP-Sidecar aktualisieren (Never touch the master!)
    try:
        from app.services.xmp_service import xmp_service
        persons = data.persons
        if persons is None:
            persons = []
            if records and records[0].payload:
                persons = records[0].payload.get("persons") or []
        xmp_service.write_sidecar(
            image_path=file_path,
            title=data.title,
            description=data.description,
            creator=data.creator,
            date=data.date,
            signature=data.signature,
            persons=persons,
        )
    except Exception as e:
        logger.warning("Konnte XMP-Sidecar nicht aktualisieren: %s", e)

    return {"status": "success", "metadata": saved}


class BatchMetadataUpdateRequest(BaseModel):
    paths: List[str] = Field(..., min_length=1, description="Liste der zu bearbeitenden Bildpfade")
    title: Optional[str] = None
    apply_title: bool = False
    date: Optional[str] = None
    apply_date: bool = False
    creator: Optional[str] = None
    apply_creator: bool = False
    description: Optional[str] = None
    apply_description: bool = False
    description_mode: str = Field("append", description="'append' (anfügen) oder 'replace' (überschreiben)")
    persons: Optional[List[str]] = None
    apply_persons: bool = False
    persons_mode: str = Field("append", description="'append' (ergänzen) oder 'replace' (überschreiben)")
    keywords: Optional[List[str]] = None
    apply_keywords: bool = False
    keywords_mode: str = Field("append", description="'append' (ergänzen) oder 'replace' (überschreiben)")
    update_xmp: bool = Field(True, description="Adobe XMP-Sidecars synchronisieren")


@router.post("/images/metadata/batch")
def batch_update_metadata(
    data: BatchMetadataUpdateRequest,
    qdrant: QdrantService = Depends(get_qdrant_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Simultane Stapelbearbeitung von Metadaten für beliebig viele Archivbilder.
    Unterstützt intelligentes Mergen / Überschreiben in SQLite, Qdrant und XMP-Sidecars.
    """
    import json
    from app.services.metadata_db import metadata_db
    from app.services.xmp_service import xmp_service

    db_updates: List[Dict[str, Any]] = []
    failed_paths: List[str] = []

    for raw_path in data.paths:
        try:
            safe_path = validate_safe_image_path(raw_path)
            abs_str = str(safe_path.resolve())
            existing = metadata_db.get_metadata(abs_str) or {}

            # Titel berechnen
            new_title = data.title if data.apply_title else existing.get("title")

            # Datum berechnen
            new_date = data.date if data.apply_date else existing.get("date")

            # Urheber berechnen
            new_creator = data.creator if data.apply_creator else existing.get("creator")

            # Beschreibung berechnen (anfügen oder ersetzen)
            if data.apply_description:
                if data.description_mode == "append":
                    ex_desc = (existing.get("description") or "").strip()
                    new_desc = f"{ex_desc}\n{data.description.strip()}".strip() if ex_desc else (data.description.strip() if data.description else "")
                else:
                    new_desc = data.description.strip() if data.description else ""
            else:
                new_desc = existing.get("description")

            # Personen berechnen (ergänzen oder ersetzen)
            if data.apply_persons:
                add_persons = [p.strip() for p in (data.persons or []) if p and p.strip()]
                if data.persons_mode == "append":
                    ex_persons = existing.get("persons") or []
                    if isinstance(ex_persons, str):
                        try:
                            ex_persons = json.loads(ex_persons)
                        except Exception:
                            ex_persons = [p.strip() for p in ex_persons.split(",") if p.strip()]
                    new_persons = list(dict.fromkeys(ex_persons + add_persons))
                else:
                    new_persons = add_persons
            else:
                new_persons = existing.get("persons") or []

            # Schlagwörter berechnen (ergänzen oder ersetzen)
            if data.apply_keywords:
                add_keywords = [k.strip() for k in (data.keywords or []) if k and k.strip()]
                if data.keywords_mode == "append":
                    ex_keywords = existing.get("keywords") or []
                    if isinstance(ex_keywords, str):
                        try:
                            ex_keywords = json.loads(ex_keywords)
                        except Exception:
                            ex_keywords = [k.strip() for k in ex_keywords.split(",") if k.strip()]
                    new_keywords = list(dict.fromkeys(ex_keywords + add_keywords))
                else:
                    new_keywords = add_keywords
            else:
                new_keywords = existing.get("keywords") or []

            db_updates.append({
                "file_path": abs_str,
                "file_name": safe_path.name,
                "signature": existing.get("signature"),
                "title": new_title,
                "date": new_date,
                "creator": new_creator,
                "description": new_desc,
                "persons": new_persons,
                "keywords": new_keywords,
                "safe_path": safe_path,
            })
        except Exception as e:
            logger.warning("Batch-Metadaten: Pfad %s übersprungen (%s)", raw_path, e)
            failed_paths.append(raw_path)

    # 1. In SQLite transaktionssicher speichern
    metadata_db.batch_upsert_metadata(db_updates)

    # 2. In Qdrant synchronisieren
    for upd in db_updates:
        try:
            records, _ = qdrant.client.scroll(
                collection_name=settings.COLLECTION_IMAGES,
                scroll_filter=rest_models.Filter(
                    should=[
                        rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=upd["file_path"])),
                        rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=upd["file_path"])),
                    ]
                ),
                limit=1,
                with_payload=False
            )
            if records:
                payload_diff = {}
                if data.apply_title:
                    payload_diff["title"] = upd["title"]
                if data.apply_date:
                    payload_diff["date"] = upd["date"]
                if data.apply_creator:
                    payload_diff["creator"] = upd["creator"]
                if data.apply_description:
                    payload_diff["description"] = upd["description"]
                if data.apply_persons:
                    payload_diff["persons"] = upd["persons"]
                if data.apply_keywords:
                    payload_diff["keywords"] = upd["keywords"]

                if payload_diff:
                    qdrant.client.set_payload(
                        collection_name=settings.COLLECTION_IMAGES,
                        payload=payload_diff,
                        points=[records[0].id],
                    )
        except Exception as qe:
            logger.debug("Qdrant-Sync für %s: %s", upd["file_path"], qe)

    # 3. XMP-Sidecars schreiben (falls aktiviert)
    if data.update_xmp:
        for upd in db_updates:
            try:
                xmp_service.write_sidecar(
                    image_path=upd["safe_path"],
                    title=upd["title"],
                    description=upd["description"],
                    creator=upd["creator"],
                    date=upd["date"],
                    signature=upd["signature"],
                    persons=upd["persons"],
                )
            except Exception as xe:
                logger.debug("XMP-Sidecar-Schreibfehler bei %s: %s", upd["file_path"], xe)

    # 4. Audit-Log protokollieren
    applied_fields = []
    if data.apply_title: applied_fields.append("Titel")
    if data.apply_date: applied_fields.append("Datierung")
    if data.apply_creator: applied_fields.append("Urheber")
    if data.apply_description: applied_fields.append(f"Beschreibung ({data.description_mode})")
    if data.apply_persons: applied_fields.append(f"Personen ({data.persons_mode})")
    if data.apply_keywords: applied_fields.append(f"Schlagwörter ({data.keywords_mode})")

    metadata_db.add_audit_log(
        action="BATCH_UPDATE_METADATA",
        target_type="IMAGE_BATCH",
        target_id=f"{len(db_updates)} Bilder",
        details={
            "count": len(db_updates),
            "failed_count": len(failed_paths),
            "applied_fields": applied_fields,
        },
        operator=curator.username if curator else "local_archivist",
    )

    return {
        "status": "success",
        "updated_count": len(db_updates),
        "failed_count": len(failed_paths),
        "applied_fields": applied_fields,
    }


class ImageEditSettingsRequest(BaseModel):
    path: str
    brightness: float = Field(0.0, description="Helligkeit von -50 bis +50")
    contrast: float = Field(0.0, description="Kontrast von -50 bis +50")
    gamma: float = Field(1.0, description="Gamma von 0.5 bis 2.0")
    sharpness: float = Field(0.0, description="Schärfung von 0 bis 100")
    rotation: int = Field(0, description="Drehung in Grad (0, 90, 180, 270)")
    fine_rotation: float = Field(0.0, description="Feinbegradigung von -10.0° bis +10.0°")
    flip_h: bool = Field(False, description="Horizontales Spiegeln (für Glasplatten)")
    saturation: float = Field(100.0, description="Farbsättigung / Entgilben von 0 bis 150")
    invert: bool = Field(False, description="Negativ-Invertierung")
    crop: Optional[Dict[str, Any]] = Field(None, description="Ausschnitt-Koordinaten")


@router.post("/images/edit-settings")
def save_image_edit_settings(
    data: ImageEditSettingsRequest,
    qdrant: QdrantService = Depends(get_qdrant_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Speichert non-destruktive Transformations-Parameter in SQLite
    und synchronisiert sie im Qdrant-Payload.
    Das Originalbild bleibt 100% unberührt.
    """
    file_path = validate_safe_image_path(data.path)
    abs_path_str = str(file_path.resolve())

    settings_dict = {
        "brightness": data.brightness,
        "contrast": data.contrast,
        "gamma": data.gamma,
        "sharpness": data.sharpness,
        "rotation": data.rotation,
        "fine_rotation": data.fine_rotation,
        "flip_h": data.flip_h,
        "saturation": data.saturation,
        "invert": data.invert,
        "crop": data.crop,
    }

    # 1. In SQLite speichern
    from app.services.metadata_db import metadata_db
    metadata_db.save_edit_settings(abs_path_str, settings_dict)

    # 2. In Qdrant synchronisieren
    try:
        records, _ = qdrant.client.scroll(
            collection_name=settings.COLLECTION_IMAGES,
            scroll_filter=rest_models.Filter(
                should=[
                    rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=abs_path_str)),
                    rest_models.FieldCondition(key="image_path", match=rest_models.MatchValue(value=abs_path_str)),
                ]
            ),
            limit=1,
            with_payload=True
        )
        if records:
            qdrant.client.set_payload(
                collection_name=settings.COLLECTION_IMAGES,
                payload={"edit_settings": settings_dict},
                points=[records[0].id],
            )
    except Exception as e:
        logger.warning("Konnte edit_settings nicht in Qdrant spiegeln: %s", e)

    return {"status": "success", "edit_settings": settings_dict}


@router.get("/images/export")
def export_processed_image_endpoint(
    path: str = Query(..., description="Dateipfad des Originalbildes"),
    format: str = Query("jpg", description="Ausgabeformat: jpg oder tiff"),
    brightness: Optional[float] = Query(None, description="Helligkeit (-50 bis 50)"),
    contrast: Optional[float] = Query(None, description="Kontrast (-50 bis 50)"),
    gamma: Optional[float] = Query(None, description="Gamma (0.5 bis 2.0)"),
    sharpness: Optional[float] = Query(None, description="Schärfung (0 bis 100)"),
    rotation: Optional[int] = Query(None, description="Rotation (0, 90, 180, 270)"),
    fine_rotation: Optional[float] = Query(None, description="Feindrehung (-10 bis 10)"),
    flip_h: Optional[bool] = Query(None, description="Horizontales Spiegeln"),
    saturation: Optional[float] = Query(None, description="Sättigung (0 bis 150)"),
    invert: Optional[bool] = Query(None, description="Negativ-Invertierung"),
    crop: Optional[str] = Query(None, description="Crop als JSON-String"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Wendet non-destruktive Transformations-Parameter via Pillow serverseitig
    auf das Originalbild an und streamt das bearbeitete Bild als Download (JPEG oder TIFF).
    Das Originalbild auf der Festplatte bleibt stets 100% unverändert.
    """
    import json
    file_path = validate_safe_image_path(path)
    ensure_item_accessible(str(file_path.resolve()), current_user)
    abs_path_str = str(file_path.resolve())

    # Lade gespeicherte Settings aus SQLite als Basis
    from app.services.metadata_db import metadata_db
    saved_settings = metadata_db.get_edit_settings(abs_path_str) or {}

    effective_settings = {
        "brightness": brightness if brightness is not None else float(saved_settings.get("brightness", 0.0)),
        "contrast": contrast if contrast is not None else float(saved_settings.get("contrast", 0.0)),
        "gamma": gamma if gamma is not None else float(saved_settings.get("gamma", 1.0)),
        "sharpness": sharpness if sharpness is not None else float(saved_settings.get("sharpness", 0.0)),
        "rotation": rotation if rotation is not None else int(saved_settings.get("rotation", 0)),
        "fine_rotation": fine_rotation if fine_rotation is not None else float(saved_settings.get("fine_rotation", 0.0)),
        "flip_h": flip_h if flip_h is not None else bool(saved_settings.get("flip_h", False)),
        "saturation": saturation if saturation is not None else float(saved_settings.get("saturation", 100.0)),
        "invert": invert if invert is not None else bool(saved_settings.get("invert", False)),
        "crop": None,
    }

    if crop:
        try:
            effective_settings["crop"] = json.loads(crop)
        except Exception:
            pass
    elif saved_settings.get("crop"):
        effective_settings["crop"] = saved_settings.get("crop")

    from app.services.image_transform_service import image_transform_service
    image_bytes, media_type, filename = image_transform_service.export_processed_image(
        file_path=file_path,
        settings=effective_settings,
        output_format=format,
    )

    return Response(
        content=image_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )




@router.get("/search/similar", response_model=List[SemanticSearchResult])
def search_similar_images(
    image_path: str = Query(..., description="Pfad zum Referenzbild"),
    limit: int = Query(default=20, ge=1, le=100),
    stack_variants: bool = Query(default=True, description="Fasst Varianten und Duplikate zu Bildstapeln zusammen"),
    clip_service: ClipService = Depends(get_clip_service),
    qdrant: QdrantService = Depends(get_qdrant_service),
    variant_service: VariantService = Depends(get_variant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Sucht optisch ähnliche Bilder zu einem vorhandenen Archivbild mittels CLIP-Embedding.
    """
    path = validate_safe_image_path(image_path)
    ensure_item_accessible(str(path.resolve()), current_user)

    try:
        image_vector = clip_service.embed_image(path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Fehler bei der Vektorisierung: {e}")

    fetch_limit = limit * 2 if stack_variants else limit
    hits = qdrant.search_images(query_vector=image_vector, limit=fetch_limit)
    results = []
    for hit in hits:
        p = hit.payload or {}
        fp = p.get("file_path") or p.get("image_path", "")
        if is_item_blocked_for_user(fp, current_user):
            continue
        results.append(
            SemanticSearchResult(
                id=str(hit.id),
                score=hit.score,
                file_path=fp,
                file_name=p.get("file_name") or p.get("filename") or Path(fp).name,
                title=p.get("title"),
                creator=p.get("creator"),
                date=p.get("date"),
                signature=p.get("signature"),
                description=p.get("description"),
                keywords=p.get("keywords") or [],
                persons=p.get("persons") or [],
            )
        )

    if stack_variants:
        results = variant_service.stack_search_results(results, similarity_threshold=0.92)

    return results[:limit]


@router.post("/search/crop", response_model=List[SemanticSearchResult])
def search_by_crop(
    request: CropSearchRequest,
    clip_service: ClipService = Depends(get_clip_service),
    qdrant: QdrantService = Depends(get_qdrant_service),
    variant_service: VariantService = Depends(get_variant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Crop-to-Search (Bildausschnitt-Suche):
    Schneidet den vom Archivar gewählten Bildausschnitt serverseitig zu,
    erzeugt das 512-dim OpenCLIP-Embedding und sucht visuell ähnliche Details im Gesamtarchiv.
    """
    file_path = validate_safe_image_path(request.image_path)
    ensure_item_accessible(str(file_path.resolve()), current_user)

    try:
        img = load_image_rgb(file_path)
        img_w, img_h = img.size

        if request.is_normalized:
            left = max(0, int(request.x * img_w))
            top = max(0, int(request.y * img_h))
            crop_w = int(request.width * img_w)
            crop_h = int(request.height * img_h)
        else:
            left = max(0, int(request.x))
            top = max(0, int(request.y))
            crop_w = int(request.width)
            crop_h = int(request.height)

        right = min(img_w, left + crop_w)
        bottom = min(img_h, top + crop_h)

        if (right - left) < 6 or (bottom - top) < 6:
            raise HTTPException(
                status_code=400,
                detail="Der gewählte Ausschnitt ist zu klein (mindestens 6x6 Pixel erforderlich)."
            )

        cropped = img.crop((left, top, right, bottom))
        crop_vector = clip_service.embed_image(cropped)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Fehler bei der Bildausschnitt-Verarbeitung: {e}")

    fetch_limit = request.limit * 2 if request.stack_variants else request.limit
    hits = qdrant.search_images(
        query_vector=crop_vector,
        limit=fetch_limit,
        score_threshold=request.score_threshold,
    )

    results = []
    for hit in hits:
        p = hit.payload or {}
        fp = p.get("file_path") or p.get("image_path", "")
        if is_item_blocked_for_user(fp, current_user):
            continue
        results.append(
            SemanticSearchResult(
                id=str(hit.id),
                score=round(hit.score, 4),
                file_path=fp,
                file_name=p.get("file_name") or p.get("filename") or Path(fp).name,
                title=p.get("title"),
                creator=p.get("creator"),
                date=p.get("date"),
                signature=p.get("signature"),
                description=p.get("description"),
                keywords=p.get("keywords") or [],
                persons=p.get("persons") or [],
            )
        )

    if request.stack_variants:
        results = variant_service.stack_search_results(results, similarity_threshold=0.92)

    return results[:request.limit]


@router.get("/images/variants")
def get_image_variants(
    path: str = Query(..., description="Dateipfad des Referenzbildes"),
    limit: int = Query(default=25, ge=1, le=100),
    score_threshold: float = Query(default=0.88, ge=0.5, le=1.0),
    variant_service: VariantService = Depends(get_variant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Sucht gezielt alle Duplikate, Größen-/Ausschnittsvarianten und Serienaufnahmen
    zu einem ausgewählten Bild im Gesamtbestand.
    """
    file_path = validate_safe_image_path(path)
    ensure_item_accessible(str(file_path.resolve()), current_user)
    res = variant_service.find_variants_for_image(
        image_path=file_path,
        limit=limit,
        score_threshold=score_threshold,
    )
    if is_viewer_only(current_user) and isinstance(res, dict):
        filtered = [v for v in res.get("variants", []) if not is_item_blocked_for_user(v.get("file_path"), current_user)]
        res["variants"] = filtered
        res["total_variants"] = len(filtered)
    return res


@router.get("/archive/variant-clusters")
def get_variant_clusters(
    eps: float = Query(default=0.075, ge=0.01, le=0.5, description="DBSCAN Epsilon für Bildvektoren"),
    min_samples: int = Query(default=2, ge=2, le=20, description="Mindestanzahl Bilder pro Stapel"),
    limit_groups: int = Query(default=100, ge=1, le=500),
    variant_service: VariantService = Depends(get_variant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert archivweite Duplikat- und Variantengruppen (Serienaufnahmen, Repros),
    damit Archivare redundante oder zusammenhängende Scans überblicken können.
    """
    res = variant_service.get_archive_variant_clusters(
        eps=eps,
        min_samples=min_samples,
        limit_groups=limit_groups,
    )
    if is_viewer_only(current_user) and isinstance(res, dict):
        filtered_groups = []
        total_stacked = 0
        for g in res.get("groups", []):
            rep = g.get("representative") or {}
            if is_item_blocked_for_user(rep.get("file_path"), current_user):
                continue
            items = [it for it in g.get("items", []) if not is_item_blocked_for_user(it.get("file_path"), current_user)]
            if len(items) < min_samples:
                continue
            g["items"] = items
            g["count"] = len(items)
            total_stacked += len(items)
            filtered_groups.append(g)
        res["groups"] = filtered_groups
        res["total_groups"] = len(filtered_groups)
        res["showing_groups"] = len(filtered_groups)
        res["total_stacked_images"] = total_stacked
    return res


@router.delete("/images/record")
def delete_image_record(
    path: Optional[str] = Query(None, description="Dateipfad des aus dem Index zu entfernenden Bildes"),
    image_id: Optional[str] = Query(None, description="Qdrant Point-ID des Bildes"),
    reason: Optional[str] = Query(default="KDG § 19 / DSGVO Art. 17 Recht auf Vergessenwerden", description="Rechtliche Begründung"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    admin: Optional[User] = Depends(require_admin),
):
    """
    Löscht ein Bild und alle assoziierten Gesichtsvektoren aus Qdrant (Recht auf Vergessenwerden, Art. 17 DSGVO).
    Sichert vor der Löschung einen revisionssicheren OAIS/KDG-Deaccessioning-Snapshot im Audit-Log.
    """
    if not path and not image_id:
        raise HTTPException(status_code=400, detail="Entweder 'path' oder 'image_id' muss angegeben werden.")

    target_ids = []
    target_paths = []
    if image_id:
        target_ids.append(image_id)
    if path:
        target_paths.append(str(Path(path).resolve()))

    # Revisionssicheres De-Accessioning-Protokoll VOR dem physischen Löschen schreiben
    for p in target_paths:
        metadata_db.record_deaccession_log(
            target_type="IMAGE",
            target_id=p,
            reason=reason or "KDG § 19 / DSGVO Art. 17 Recht auf Vergessenwerden",
            operator=admin.username if admin else "local_archivist",
        )

    for tid in target_ids:
        metadata_db.add_audit_log(
            action="DEACCESS_RECORD",
            target_type="IMAGE_ID",
            target_id=tid,
            details={"image_id": tid, "reason": reason, "law": "KDG § 19 / DSGVO Art. 17"},
            operator=admin.username if admin else "local_archivist",
        )

    qdrant.delete_images(target_ids)
    qdrant.delete_faces_by_parent_images(target_ids, file_paths=target_paths)

    # SQLite-Metadaten bereinigen
    for p in target_paths:
        metadata_db.delete_metadata(p)

    return {
        "status": "success",
        "deleted_image_ids": target_ids,
        "deleted_paths": target_paths,
        "reason": reason,
    }


@router.post("/images/protection")
def update_item_protection(
    request: ItemProtectionRequest,
    curator: Optional[User] = Depends(require_curator),
):
    """
    Setzt oder modifiziert eine archivische Schutzfrist / Sperrvermerk für ein Bilddokument (§ 29 KDG).
    """
    res = metadata_db.set_item_protection(
        file_path=request.path,
        is_blocked=request.is_blocked,
        embargo_until=request.embargo_until,
        protection_reason=request.protection_reason,
        access_status=request.access_status,
        operator=curator.username if curator else "local_curator",
    )
    return {"status": "success", "protection": res}


@router.get("/system/audit-log")
def get_audit_log(
    limit: int = Query(default=100, ge=1, le=1000, description="Maximale Anzahl der Einträge"),
    target_type: Optional[str] = Query(None, description="Optionaler Filter nach Zieltyp (IMAGE, CLUSTER, FACE)"),
    target_id: Optional[str] = Query(None, description="Optionaler Filter nach Ziel-ID"),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Liefert das archivische KDG/DSGVO-Audit-Log für Kuration,
    Namensänderungen und Löschungen (§§ 18, 19 KDG).
    """
    return metadata_db.get_audit_logs(limit=limit, target_type=target_type, target_id=target_id)


def _sanitize_csv_cell(value: Any) -> Any:
    """Entschärft mögliche Tabellenkalkulations-Formeln (=, +, -, @, Tab, CR) gegen CSV-Injection."""
    if isinstance(value, str) and value:
        stripped = value.lstrip()
        if (stripped and stripped[0] in ("=", "+", "-", "@")) or value[0] in ("\t", "\r"):
            return f"'{value}"
    return value


@router.get("/system/audit-log/export")
def export_audit_log(
    export_format: str = Query("json", alias="format", description="Export-Format: json oder csv"),
    limit: int = Query(default=1000, ge=1, le=10000),
    target_type: Optional[str] = Query(None),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Exportiert das KDG/DSGVO-Audit-Log für behördliche Datenschutzprüfungen (JSON / CSV).
    """
    import csv
    import io
    import json

    logs = metadata_db.get_audit_logs(limit=limit, target_type=target_type)

    if export_format.lower() == "csv":
        output = io.StringIO()
        fieldnames = ["id", "timestamp", "action", "target_type", "target_id", "operator", "details"]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for log in logs:
            row = dict(log)
            if isinstance(row.get("details"), (dict, list)):
                row["details"] = json.dumps(row["details"], ensure_ascii=False)
            row = {k: _sanitize_csv_cell(v) for k, v in row.items()}
            writer.writerow(row)

        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=kdg_audit_log_export.csv"},
        )
    else:
        return Response(
            content=json.dumps(logs, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=kdg_audit_log_export.json"},
        )


class PdfExportItem(BaseModel):
    file_path: str
    file_name: Optional[str] = None
    title: Optional[str] = None
    date: Optional[str] = None
    creator: Optional[str] = None
    signature: Optional[str] = None
    persons: List[str] = []
    notes: Optional[str] = None


class PdfExportRequest(BaseModel):
    title: str = Field(default="Archiv-Kontaktabzug", description="Dokumenttitel")
    subtitle: Optional[str] = Field(None, description="Untertitel oder Vermerk")
    layout: str = Field(default="grid", description="'grid' (Raster 2x3) oder 'dossier' (1 Bild/Seite)")
    include_notes: bool = Field(default=True, description="Kuratoren-Notizen andrucken")
    items: List[PdfExportItem] = Field(..., min_length=1, description="Ausgewählte Bilder")


@router.post("/export/pdf")
def export_pdf(
    request: PdfExportRequest,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Erstellt ein professionelles, druckfähiges DIN-A4-PDF (Kontaktabzug oder Einzeldossier)
    aus den übergebenen Bildern des digitalen Leuchttischs.
    """
    from datetime import datetime
    from app.services.pdf_export_service import pdf_export_service

    _ensure_export_items_accessible(request.items, current_user)

    items_dict = [it.model_dump() for it in request.items]

    if request.layout == "dossier":
        pdf_bytes = pdf_export_service.generate_dossier(
            items=items_dict,
            title=request.title,
            subtitle=request.subtitle,
            include_notes=request.include_notes,
        )
        safe_prefix = "Archiv_Dossier"
    else:
        pdf_bytes = pdf_export_service.generate_contact_sheet(
            items=items_dict,
            title=request.title,
            subtitle=request.subtitle,
            include_notes=request.include_notes,
        )
        safe_prefix = "Kontaktabzug"

    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"{safe_prefix}_{date_str}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )


class XmpExportItem(BaseModel):
    file_path: str
    file_name: Optional[str] = None
    title: Optional[str] = None
    date: Optional[str] = None
    creator: Optional[str] = None
    signature: Optional[str] = None
    persons: List[str] = []
    notes: Optional[str] = None


class XmpBatchRequest(BaseModel):
    items: List[XmpExportItem] = Field(..., min_length=1)


@router.get("/images/xmp")
def get_image_xmp(
    path: str = Query(..., description="Dateipfad des Archivbildes"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert die standardkonforme Adobe XMP Sidecar-Datei (XML) für ein einzelnes Bild.
    Enthält Titel, Urheber, Datum, Signatur und biometrisch identifizierte Personen (Iptc4xmpExt:PersonInImage).
    """
    from app.services.xmp_service import xmp_service
    file_path = validate_safe_image_path(path)
    ensure_item_accessible(str(file_path.resolve()), current_user)

    meta = {}
    persons = []

    records, _ = qdrant.client.scroll(
        collection_name=settings.COLLECTION_IMAGES,
        scroll_filter=rest_models.Filter(
            must=[rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=str(file_path)))]
        ),
        limit=1,
        with_payload=True
    )
    if records and records[0].payload:
        p = records[0].payload
        meta = {
            "title": p.get("title"),
            "creator": p.get("creator"),
            "date": p.get("date"),
            "signature": p.get("signature"),
            "description": p.get("description"),
        }
        persons = p.get("persons") or []

    xmp_content = xmp_service.generate_xmp_content(
        file_path=file_path,
        title=meta.get("title"),
        description=meta.get("description"),
        creator=meta.get("creator"),
        date=meta.get("date"),
        signature=meta.get("signature"),
        persons=persons,
        verified_only=is_viewer_only(current_user),
        qdrant_service=qdrant,
    )

    filename = f"{file_path.stem}.xmp"
    return Response(
        content=xmp_content,
        media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )


@router.post("/images/xmp/write")
def write_image_xmp(
    path: str = Query(..., description="Dateipfad des Archivbildes"),
    force_mirror: bool = Query(default=True, description="Speicherung im lokalen Spiegelordner (Standard: True zum Schutz der Master-Verzeichnisse)"),
    qdrant: QdrantService = Depends(get_qdrant_service),
    curator: Optional[User] = Depends(require_curator),
):
    """
    Schreibt die XMP-Sidecar-Datei physisch auf die Festplatte (standardmäßig im lokalen
    Metadaten-Spiegelordner zum Schutz der Master-Verzeichnisse).
    """
    from app.services.xmp_service import xmp_service
    if not force_mirror and getattr(settings, "ARCHIVE_READ_ONLY_MASTERS", True):
        raise HTTPException(
            status_code=403,
            detail="Master-Schreibschutz aktiv (ARCHIVE_READ_ONLY_MASTERS=True): XMP-Sidecars dürfen nur im Spiegelverzeichnis gespeichert werden (force_mirror=True).",
        )
    file_path = validate_safe_image_path(path)

    meta = {}
    persons = []
    records, _ = qdrant.client.scroll(
        collection_name=settings.COLLECTION_IMAGES,
        scroll_filter=rest_models.Filter(
            must=[rest_models.FieldCondition(key="file_path", match=rest_models.MatchValue(value=str(file_path)))]
        ),
        limit=1,
        with_payload=True
    )
    if records and records[0].payload:
        p = records[0].payload
        meta = {
            "title": p.get("title"),
            "creator": p.get("creator"),
            "date": p.get("date"),
            "signature": p.get("signature"),
            "description": p.get("description"),
            "iconclass": p.get("iconclass"),
        }
        persons = p.get("persons") or []

    result = xmp_service.write_sidecar(
        image_path=file_path,
        title=meta.get("title"),
        description=meta.get("description"),
        creator=meta.get("creator"),
        date=meta.get("date"),
        signature=meta.get("signature"),
        persons=persons,
        iconclass=meta.get("iconclass"),
        force_mirror=force_mirror,
    )
    metadata_db.add_audit_log(
        action="WRITE_XMP",
        target_type="IMAGE",
        target_id=str(file_path),
        details={"location": result.get("location"), "force_mirror": force_mirror},
        operator=curator.username if curator else "curator",
    )
    return result


@router.post("/export/xmp-zip")
def export_xmp_zip(
    request: XmpBatchRequest,
    qdrant: QdrantService = Depends(get_qdrant_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Bündelt XMP-Sidecars für eine Liste ausgewählter Bilder in ein ZIP-Archiv.
    Im Lesesaal-Modus (Viewer) werden unbestätigte KI_AUTO-Regionen ausgeblendet (§ 11 KDG).
    """
    from datetime import datetime
    from app.services.xmp_service import xmp_service

    _ensure_export_items_accessible(request.items, current_user)

    items_dict = [it.model_dump() for it in request.items]
    zip_bytes = xmp_service.generate_zip_export(
        items_dict,
        verified_only=is_viewer_only(current_user),
        qdrant_service=qdrant,
    )

    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"XMP_Sidecars_{date_str}.zip"

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )


class FindbuchExportRequest(BaseModel):
    items: List[XmpExportItem] = Field(..., min_length=1)
    archive_name: Optional[str] = Field(default="Historisches Archiv", description="Name der Institution / des Archivs")
    collection_title: Optional[str] = Field(default="Leuchttisch-Bestand", description="Bezeichnung der Mappe / Findbuch-Titel")


@router.post("/export/findbuch-csv")
def export_findbuch_csv(
    request: FindbuchExportRequest,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Erzeugt ein archivisches Findbuch als Excel-kompatible CSV-Datei (UTF-8 mit BOM, Semikolon-getrennt)
    gemäß ISAD(G) / Dublin Core Standards.
    """
    import csv
    import io
    from datetime import datetime

    _ensure_export_items_accessible(request.items, current_user)

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")

    # Header-Informationen
    writer.writerow([f"# FINDBUCH / BESTANDSÜBERSICHT: {request.collection_title}"])
    writer.writerow([f"# Institution: {request.archive_name}"])
    writer.writerow([f"# Erstellt am: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"])
    writer.writerow([f"# Anzahl Verzeichnungseinheiten: {len(request.items)}"])
    writer.writerow([])

    # Spaltenköpfe
    writer.writerow([
        "Lfd. Nr.",
        "Archivsignatur",
        "Titel / Enthält-Vermerk",
        "Datierung",
        "Urheber / Fotograf",
        "Dargestellte Personen",
        "Archivalische Notizen",
        "Dateiname",
        "Dateipfad"
    ])

    for idx, it in enumerate(request.items, start=1):
        persons_str = ", ".join(it.persons) if it.persons else ""
        writer.writerow([
            idx,
            _sanitize_csv_cell(it.signature or ""),
            _sanitize_csv_cell(it.title or it.file_name or f"Objekt {idx}"),
            _sanitize_csv_cell(it.date or ""),
            _sanitize_csv_cell(it.creator or ""),
            _sanitize_csv_cell(persons_str),
            _sanitize_csv_cell(it.notes or ""),
            _sanitize_csv_cell(it.file_name or (Path(it.file_path).name if it.file_path else "")),
            _sanitize_csv_cell(it.file_path or ""),
        ])

    csv_data = output.getvalue().encode("utf-8-sig")  # UTF-8 mit BOM für Microsoft Excel
    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"Findbuch_{date_str}.csv"

    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        }
    )


@router.post("/export/ead-xml")
def export_ead_xml(
    request: FindbuchExportRequest,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Erzeugt ein standardkonformes EAD3-XML-Paket (Encoded Archival Description)
    nach ISAD(G) für Archivportale (Archivportal-D, Bundesarchiv) und AIS (ScopeArchiv, ACTApro).
    """
    from datetime import datetime
    from app.services.ead_lido_service import ead_lido_service

    _ensure_export_items_accessible(request.items, current_user)

    items_dict = [it.model_dump() for it in request.items]
    xml_bytes = ead_lido_service.generate_ead3(
        items=items_dict,
        archive_name=request.archive_name or "Historisches Archiv",
        collection_title=request.collection_title or "Archivischer Bildbestand",
    )
    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"EAD3_{date_str}.xml"

    return Response(
        content=xml_bytes,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )


@router.post("/export/lido-xml")
def export_lido_xml(
    request: FindbuchExportRequest,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Erzeugt ein standardkonformes LIDO 1.1 XML-Paket (Lightweight Information Describing Objects)
    für Museen, Sammlungen, die Deutsche Digitale Bibliothek (DDB) und Europeana.
    """
    from datetime import datetime
    from app.services.ead_lido_service import ead_lido_service

    _ensure_export_items_accessible(request.items, current_user)

    items_dict = [it.model_dump() for it in request.items]
    xml_bytes = ead_lido_service.generate_lido(
        items=items_dict,
        archive_name=request.archive_name or "Historisches Archiv",
        collection_title=request.collection_title or "Archivischer Bildbestand",
    )
    date_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"LIDO_{date_str}.xml"

    return Response(
        content=xml_bytes,
        media_type="application/xml; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-cache",
        },
    )




