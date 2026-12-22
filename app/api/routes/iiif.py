"""
IIIF Image API 3.0 Endpunkte für hochauflösende Betrachtung mit OpenSeadragon / Mirador.
"""

import re
from typing import Dict, Optional
from fastapi import APIRouter, Depends, Request, Response, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from app.core.auth import User, get_current_user, is_viewer_only, require_viewer
from app.core.config import settings
from app.services.iiif_service import iiif_service
from app.services.metadata_db import metadata_db

router = APIRouter(prefix="/iiif", tags=["IIIF Image API 3.0"])

_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")


def _get_iiif_cors_headers(request: Request) -> Dict[str, str]:
    """Erstellt CORS-Header ausschließlich für in CORS_ORIGINS freigegebene Origins."""
    origins = getattr(settings, "CORS_ORIGINS", []) or []
    if "*" in origins:
        return {"Access-Control-Allow-Origin": "*"}
    origin = request.headers.get("origin")
    if origin and origin in origins:
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
    return {}


def _resolve_base_url(request: Request) -> str:
    """Ermittelt die Basis-URL und akzeptiert X-Forwarded-* nur von vertrauenswürdigen Proxies."""
    base_url = str(request.base_url).rstrip("/")
    client_host = request.client.host if request.client else ""
    trusted = getattr(settings, "TRUSTED_PROXY_HOSTS", ["127.0.0.1", "::1"]) or []
    if client_host in trusted:
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").strip().lower()
        forwarded_host = (request.headers.get("x-forwarded-host") or "").strip()
        if forwarded_proto in ("http", "https") and forwarded_host and _SAFE_HOST_RE.match(forwarded_host):
            base_url = f"{forwarded_proto}://{forwarded_host}"
    return base_url


@router.get("/{identifier}/info.json")
async def get_iiif_info(
    identifier: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert die IIIF Image API 3.0 info.json Spezifikation für ein Archivbild.
    """
    file_path = iiif_service.decode_identifier(identifier)
    if is_viewer_only(current_user) and metadata_db.is_item_blocked(file_path):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Archivische Schutzfrist aktiv (KDG § 29).",
        )

    base_url = _resolve_base_url(request)
    info = iiif_service.get_image_info(identifier, base_url=base_url)
    headers = {
        **_get_iiif_cors_headers(request),
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Link": '<http://iiif.io/api/image/3/context.json>; rel="http://www.w3.org/ns/json-ld#context"',
        "Cache-Control": "public, max-age=86400",
    }
    return JSONResponse(
        content=info,
        media_type='application/ld+json;profile="http://iiif.io/api/image/3/context.json"',
        headers=headers,
    )


@router.get("/{identifier}/manifest.json")
@router.get("/{identifier}/manifest")
async def get_iiif_manifest(
    identifier: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert das IIIF Presentation API 3.0 Manifest für ein Archivbild.
    Bündelt Vorder- und Rückseiten (Recto/Verso) automatisch in zwei Canvases
    für Mirador, Universal Viewer und OpenSeadragon.
    """
    file_path = iiif_service.decode_identifier(identifier)
    if is_viewer_only(current_user) and metadata_db.is_item_blocked(file_path):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Archivische Schutzfrist aktiv (KDG § 29).",
        )

    base_url = _resolve_base_url(request)
    manifest = iiif_service.get_manifest(identifier, base_url=base_url)
    headers = {
        **_get_iiif_cors_headers(request),
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Link": '<http://iiif.io/api/presentation/3/context.json>; rel="http://www.w3.org/ns/json-ld#context"',
        "Cache-Control": "public, max-age=86400",
    }
    return JSONResponse(
        content=manifest,
        media_type='application/ld+json;profile="http://iiif.io/api/presentation/3/context.json"',
        headers=headers,
    )


@router.get("/{identifier}")
async def redirect_to_info(
    identifier: str,
    current_user: User = Depends(require_viewer),
):
    """Leitet den Basis-Identifier gemäß IIIF-Spezifikation auf /info.json weiter."""
    return RedirectResponse(url=f"/api/iiif/{identifier}/info.json", status_code=303)


@router.get("/{identifier}/{region}/{size}/{rotation}/{quality_and_format}")
async def get_iiif_tile(
    identifier: str,
    region: str,
    size: str,
    rotation: str,
    quality_and_format: str,
    request: Request,
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert eine berechnete Bildkachel gemäß IIIF Image API 3.0:
    Format: {region}/{size}/{rotation}/{quality}.{format}
    Beispiel: /api/iiif/XYZ/0,0,512,512/512,/0/default.webp
    """
    file_path = iiif_service.decode_identifier(identifier)
    if is_viewer_only(current_user) and metadata_db.is_item_blocked(file_path):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Archivische Schutzfrist aktiv (KDG § 29).",
        )

    if "." not in quality_and_format:
        raise HTTPException(
            status_code=400,
            detail="Letztes Pfadsegment muss im Format {quality}.{format} vorliegen (z. B. default.jpg).",
        )

    quality, fmt = quality_and_format.rsplit(".", 1)

    tile_bytes, media_type = iiif_service.render_tile(
        identifier=identifier,
        region=region,
        size=size,
        rotation=rotation,
        quality=quality,
        fmt=fmt,
    )

    headers = {
        **_get_iiif_cors_headers(request),
        "Cache-Control": "public, max-age=604800, immutable",
        "Link": '<http://iiif.io/api/image/3/context.json>; rel="http://www.w3.org/ns/json-ld#context"',
    }
    return Response(
        content=tile_bytes,
        media_type=media_type,
        headers=headers,
    )
