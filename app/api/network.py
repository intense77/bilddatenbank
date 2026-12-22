"""
FastAPI-Routen für Personen-Netzwerke & Co-Occurrence-Analyse.
Ermöglicht das Erkennen gemeinsamer Bildauftritte, Schnittmengen-Recherchen
und interaktive Beziehungs-Graphen.
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, HTTPException

from app.api.deps import get_network_service
from app.core.config import settings
from app.core.auth import (
    User,
    get_current_user,
    is_cluster_blocked_for_user,
    is_item_blocked_for_user,
    is_viewer_only,
)
from app.services.network_service import NetworkService, normalize_cluster_id

router = APIRouter(tags=["Personen-Netzwerk"])


def _ensure_biometrics_enabled() -> None:
    if not settings.ENABLE_FACE_RECOGNITION:
        raise HTTPException(
            status_code=403,
            detail="Biometrische Gesichtserkennung ist in der Systemkonfiguration deaktiviert (ENABLE_FACE_RECOGNITION=false).",
        )


def _ensure_cluster_accessible(cluster_id: str, current_user: Optional[User]) -> None:
    if is_cluster_blocked_for_user(normalize_cluster_id(cluster_id), current_user) or is_cluster_blocked_for_user(
        cluster_id, current_user
    ):
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Für diese Person besteht ein archivischer Schutzvermerk (KDG § 29).",
        )


@router.get("/network/person/{cluster_id}/co-occurrences", response_model=List[Dict[str, Any]])
def get_person_co_occurrences(
    cluster_id: str,
    limit: int = Query(default=15, ge=1, le=100, description="Maximale Anzahl an Begleitpersonen"),
    network_service: NetworkService = Depends(get_network_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Ermittelt alle Personen, die auf denselben Bildern wie cluster_id vorkommen.
    Liefert Liste: [{"cluster_id": str, "name": str, "shared_count": int, "thumbnail_url": str}]
    """
    _ensure_biometrics_enabled()
    _ensure_cluster_accessible(cluster_id, current_user)
    results = network_service.get_co_occurrences(cluster_id=cluster_id, limit=limit)
    if is_viewer_only(current_user):
        results = [
            r for r in results
            if not is_cluster_blocked_for_user(r.get("cluster_id"), current_user)
            and not str(r.get("name") or "").startswith("Person #")
        ]
    return results


@router.get("/network/person/{cluster_id}/graph")
def get_person_network_graph(
    cluster_id: str,
    depth: int = Query(default=1, ge=1, le=2, description="Netzwerktiefe (1 = direkte Nachbarn, 2 = 2. Grad)"),
    min_shared: int = Query(default=2, ge=1, le=50, description="Mindestanzahl gemeinsamer Fotos für eine Kante"),
    network_service: NetworkService = Depends(get_network_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Baut ein Knoten-Kanten-JSON (nodes, edges) für vis-network / Cytoscape:
    - nodes: id, label, image, size, shape
    - edges: from, to, value (gemeinsame Fotos)
    """
    _ensure_biometrics_enabled()
    _ensure_cluster_accessible(cluster_id, current_user)
    graph = network_service.get_network_graph(cluster_id=cluster_id, depth=depth, min_shared=min_shared)
    if is_viewer_only(current_user) and isinstance(graph, dict):
        allowed_nodes = []
        allowed_ids = set()
        for node in graph.get("nodes", []):
            nid = node.get("id")
            if is_cluster_blocked_for_user(nid, current_user):
                continue
            if not node.get("is_root") and str(node.get("label") or "").startswith("Person #"):
                continue
            allowed_nodes.append(node)
            allowed_ids.add(nid)
        graph["nodes"] = allowed_nodes
        graph["edges"] = [
            e for e in graph.get("edges", [])
            if e.get("from") in allowed_ids and e.get("to") in allowed_ids
        ]
        graph["total_nodes"] = len(graph["nodes"])
        graph["total_edges"] = len(graph["edges"])
    return graph


@router.get("/network/shared-images", response_model=List[Dict[str, Any]])
def get_shared_images(
    person_a: str = Query(..., description="Cluster ID von Person A (z. B. 83 oder cluster_83)"),
    person_b: str = Query(..., description="Cluster ID von Person B (z. B. 0 oder cluster_0)"),
    limit: int = Query(default=100, ge=1, le=500, description="Maximale Anzahl gemeinsamer Bilder"),
    network_service: NetworkService = Depends(get_network_service),
    current_user: Optional[User] = Depends(get_current_user),
):
    """
    Liefert die Schnittmenge aller Bilder, auf denen Person A und Person B gleichzeitig markiert sind.
    """
    _ensure_biometrics_enabled()
    _ensure_cluster_accessible(person_a, current_user)
    _ensure_cluster_accessible(person_b, current_user)
    images = network_service.get_shared_images(cluster_a=person_a, cluster_b=person_b, limit=limit)
    if is_viewer_only(current_user):
        images = [img for img in images if not is_item_blocked_for_user(img.get("file_path"), current_user)]
    return images
