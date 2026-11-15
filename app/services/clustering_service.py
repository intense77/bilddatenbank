import io
import json
import time
import math
import base64
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np
from PIL import Image
from sklearn.cluster import DBSCAN
from qdrant_client.http import models as rest_models

from app.core.config import settings
from app.services.qdrant_service import QdrantService
from app.services.clip_service import load_image_rgb
from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)


def generate_face_crop_base64(
    file_path: str,
    bbox: List[int],
    target_size: int = 160,
    padding_pct: float = 0.15,
) -> Optional[str]:
    """
    Schneidet das Gesicht basierend auf der Bounding Box aus und gibt einen
    Base64-kodierten JPEG-String (Data URL) für Vorschaubilder zurück.
    Nutzt den Thumbnail-Cache, um wiederholte Dekodierungen großer Scans zu vermeiden.
    """
    try:
        from app.services.thumbnail_service import thumbnail_service
        path = Path(file_path)
        crop_bytes = thumbnail_service.get_or_create_face_crop(
            file_path=path,
            bbox=bbox,
            target_size=target_size,
            padding_pct=padding_pct,
        )
        if not crop_bytes:
            return None
        mime = "image/webp" if crop_bytes.startswith(b"RIFF") else "image/jpeg"
        encoded = base64.b64encode(crop_bytes).decode("utf-8")
        return f"data:{mime};base64,{encoded}"
    except Exception as e:
        logger.warning("Vorschaubild konnte nicht generiert werden (%s, bbox=%s): %s", file_path, bbox, e)
        return None


class ClusteringService:
    """
    Service zur automatischen Personen-Clusterung aus Gesichts-Embeddings.
    Lädt alle Gesichter aus Qdrant, wendet DBSCAN an und aktualisiert die cluster_id.
    """

    def __init__(self, qdrant_service: Optional[QdrantService] = None):
        self.qdrant = qdrant_service or QdrantService()
        self._clusters_cache: Optional[List[Dict[str, Any]]] = None
        self._cache_timestamp: float = 0.0

    def invalidate_clusters_cache(self):
        """Invalidiert den Zwischenspeicher der Cluster-Listen."""
        self._clusters_cache = None
        self._cache_timestamp = 0.0

    def fetch_all_faces(self, batch_size: int = 2000, with_vectors: bool = True) -> List[Dict[str, Any]]:
        """Lädt Punkte aus der Collection archive_faces, optional ohne Vektoren zur Speicherschonung."""
        faces = []
        offset = None

        while True:
            records, next_offset = self.qdrant.client.scroll(
                collection_name=settings.COLLECTION_FACES,
                limit=batch_size,
                offset=offset,
                with_payload=True,
                with_vectors=with_vectors,
            )

            for record in records:
                faces.append({
                    "id": record.id,
                    "vector": getattr(record, "vector", None),
                    "payload": record.payload or {},
                })

            if next_offset is None or len(records) == 0:
                break
            offset = next_offset

        return faces

    def fetch_all_face_vectors(self, batch_size: int = 5000) -> Tuple[List[str], np.ndarray]:
        """
        Lädt schlank, schnell und speicherschonend ausschließlich IDs und Vektoren aus Qdrant.
        Verzichtet vollständig auf Payloads (spart bis zu 95 % Heap-Speicher und Serialisierungs-Overhead).
        """
        point_ids: List[str] = []
        vector_chunks: List[np.ndarray] = []
        offset = None

        logger.info("Lade Gesichtsvektoren aus Qdrant ('%s') in Batches von %d...", settings.COLLECTION_FACES, batch_size)

        while True:
            records, next_offset = self.qdrant.client.scroll(
                collection_name=settings.COLLECTION_FACES,
                limit=batch_size,
                offset=offset,
                with_payload=False,
                with_vectors=True,
            )

            if records:
                for r in records:
                    point_ids.append(str(r.id))
                chunk_vecs = np.array([r.vector for r in records], dtype=np.float32)
                vector_chunks.append(chunk_vecs)

            if next_offset is None or len(records) == 0:
                break
            offset = next_offset

        if vector_chunks:
            vectors = np.vstack(vector_chunks)
        else:
            vectors = np.empty((0, settings.FACE_VECTOR_SIZE), dtype=np.float32)

        del vector_chunks
        import gc
        gc.collect()

        return point_ids, vectors

    def _cluster_vectors_chunked(
        self,
        vectors_np: np.ndarray,
        eps: float = 0.35,
        min_samples: int = 2,
        chunk_size: int = 2000,
    ) -> np.ndarray:
        """
        Speicher- und rechenoptimierter DBSCAN-Algorithmus für zehntausende bis hunderttausende
        L2-normalisierte 512-dim Embeddings.
        
        Vermeidet den Fluch der Dimensionalität in Scikit-learns BallTree (der 50 GB RAM belegte)
        durch stückweise Matrixmultiplikation (GPU-TensorCores via PyTorch CUDA oder CPU)
        und Disjoint-Set-Union (Union-Find) für verbundene Dichte-Komponenten.
        
        Speicherbedarf: < 2 GB RAM (statt 53 GB) bei > 200.000 Gesichtern.
        Laufzeit: wenige Sekunden auf GPU, ~1 Minute auf CPU.
        """
        import torch

        N = vectors_np.shape[0]
        if N == 0:
            return np.empty((0,), dtype=np.int32)

        device = "cuda" if torch.cuda.is_available() else "cpu"
        threshold = float(1.0 - eps)

        logger.info(
            "Starte chunked DBSCAN (N=%d, eps=%.2f -> Cosine-Schwelle=%.2f, min_samples=%d) auf Device '%s'...",
            N, eps, threshold, min_samples, device,
        )

        try:
            X = torch.tensor(vectors_np, dtype=torch.float32, device=device)
            # L2-Normalisierung sicherstellen
            X = X / torch.norm(X, dim=1, keepdim=True).clamp(min=1e-9)
            if device == "cuda":
                X = X.half()
        except Exception as cuda_err:
            logger.warning("GPU-Allokation für Clustering fehlgeschlagen (%s), wechsle auf CPU...", cuda_err)
            device = "cpu"
            X = torch.tensor(vectors_np, dtype=torch.float32, device="cpu")
            X = X / torch.norm(X, dim=1, keepdim=True).clamp(min=1e-9)

        # 1. Grad-Zählung zur Ermittlung von Kernpunkten (Core Points)
        degrees = torch.zeros(N, dtype=torch.int32, device=device)
        for start_idx in range(0, N, chunk_size):
            end_idx = min(start_idx + chunk_size, N)
            chunk = X[start_idx:end_idx]
            sims = torch.mm(chunk, X.t())
            sims.fill_diagonal_(-1.0)
            degrees[start_idx:end_idx] = (sims >= threshold).sum(dim=1).to(torch.int32)

        is_core = (degrees >= (min_samples - 1)).cpu().numpy()

        # Union-Find für Clusterbildung
        parent = np.arange(N, dtype=np.int32)

        def find(i: int) -> int:
            path = []
            while parent[i] != i:
                path.append(i)
                i = parent[i]
            for p in path:
                parent[p] = i
            return i

        def union(i: int, j: int) -> None:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj

        # 2. Verknüpfung von Kernpunkten & Zuweisung von Randpunkten
        border_assignments: Dict[int, int] = {}

        for start_idx in range(0, N, chunk_size):
            end_idx = min(start_idx + chunk_size, N)
            chunk = X[start_idx:end_idx]
            sims = torch.mm(chunk, X.t())
            sims.fill_diagonal_(-1.0)

            for local_i in range(end_idx - start_idx):
                global_i = start_idx + local_i
                matches = torch.nonzero(sims[local_i] >= threshold).flatten().cpu().numpy()

                if is_core[global_i]:
                    for m in matches:
                        m_int = int(m)
                        if is_core[m_int] and m_int > global_i:
                            union(global_i, m_int)
                        elif not is_core[m_int] and m_int not in border_assignments:
                            border_assignments[m_int] = global_i
                else:
                    for m in matches:
                        m_int = int(m)
                        if is_core[m_int] and global_i not in border_assignments:
                            border_assignments[global_i] = m_int

        # Tensor-Speicher sofort freigeben
        del X
        del degrees
        import gc
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()

        # Cluster-Labels generieren (0, 1, 2, ... bzw. -1 für Rauschen)
        labels = np.full(N, -1, dtype=np.int32)
        cluster_map: Dict[int, int] = {}
        current_label = 0

        for i in range(N):
            if is_core[i]:
                root = find(i)
                if root not in cluster_map:
                    cluster_map[root] = current_label
                    current_label += 1
                labels[i] = cluster_map[root]

        for border_i, core_target in border_assignments.items():
            root = find(core_target)
            if root in cluster_map:
                labels[border_i] = cluster_map[root]

        return labels

    def run_clustering(
        self,
        eps: float = 0.35,
        min_samples: int = 2,
    ) -> Dict[str, Any]:
        """
        Führt das speicheroptimierte DBSCAN-Clustering für alle Gesichter durch:
        - Lädt Vektoren gestreamt ohne Payloads (< 500 MB RAM für 200k Gesichter)
        - Stückweise Inferenz auf GPU/CPU (< 1.5 GB RAM)
        - Aktualisiert cluster_id im Qdrant-Payload in Batches von 1.000 Punkten
        - Tastet bestehende Klarnamen (label) auf den Gesichtern NICHT an!
        """
        logger.info("Lade Gesichts-Embeddings aus Qdrant ('%s')...", settings.COLLECTION_FACES)
        point_ids, vectors = self.fetch_all_face_vectors(batch_size=5000)
        total_faces = len(point_ids)
        logger.info(
            "%d Gesichts-Punkte aus Qdrant geladen (Matrix-Shape: %s, ~%.1f MB).",
            total_faces,
            vectors.shape,
            vectors.nbytes / (1024**2),
        )

        if total_faces < min_samples:
            logger.info("Zu wenige Gesichter (%d) für Clustering (min_samples=%d).", total_faces, min_samples)
            return {
                "total_faces": total_faces,
                "clusters_found": 0,
                "clustered_faces": 0,
                "noise_faces": total_faces,
                "message": "Zu wenige Gesichter für die Clusterung vorhanden.",
            }

        labels = self._cluster_vectors_chunked(vectors, eps=eps, min_samples=min_samples)

        cluster_counts: Dict[str, int] = {}
        points_by_cluster: Dict[str, List[Any]] = {}
        noise_points: List[Any] = []

        for point_id, label in zip(point_ids, labels):
            if label == -1:
                noise_points.append(point_id)
            else:
                c_id = f"cluster_{label}"
                points_by_cluster.setdefault(c_id, []).append(point_id)
                cluster_counts[c_id] = cluster_counts.get(c_id, 0) + 1

        logger.info(
            "Clustering abgeschlossen: %d Cluster identifiziert, %d Gesichter zugeordnet, %d Einzelgänger/Rauschen.",
            len(points_by_cluster),
            sum(cluster_counts.values()),
            len(noise_points),
        )

        # Vorhandene Gesichts-Labels aus Qdrant abrufen, um Klarnamen in der SQLite-Übersicht zuzuordnen
        labeled_records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must_not=[
                    rest_models.IsEmptyCondition(is_empty=rest_models.PayloadField(key="label")),
                    rest_models.IsNullCondition(is_null=rest_models.PayloadField(key="label")),
                ]
            ),
            limit=50000,
            with_payload=["label"],
            with_vectors=False,
        )
        face_to_label = {
            str(r.id): r.payload.get("label")
            for r in labeled_records
            if r.payload and r.payload.get("label")
        }

        from collections import Counter, defaultdict
        person_to_cluster_counts: Dict[str, Counter] = defaultdict(Counter)
        for c_id, p_ids in points_by_cluster.items():
            for pid in p_ids:
                lbl = face_to_label.get(pid)
                if lbl and lbl.strip():
                    person_to_cluster_counts[lbl.strip()][c_id] += 1

        # Jede Person darf systemweit exakt EINEM primären Haupt-Cluster zugeordnet sein!
        cluster_labels: Dict[str, str] = {}
        for person, c_counts in person_to_cluster_counts.items():
            best_cid, count = c_counts.most_common(1)[0]
            cluster_labels[best_cid] = person

        # Qdrant Payload gebatcht aktualisieren (verhindert Request-Timeouts & WAL-Überlastung)
        logger.info("Aktualisiere Qdrant-Payloads für %d geclusterte Gruppen und %d Rauschpunkte...",
                    len(points_by_cluster), len(noise_points))

        # 1. Geclusterte Punkte: Ausschließlich cluster_id setzen (Niemals unbestätigte Labels injizieren!)
        BATCH_POINTS = 1000
        for c_id, p_ids in points_by_cluster.items():
            for i in range(0, len(p_ids), BATCH_POINTS):
                chunk = p_ids[i : i + BATCH_POINTS]
                self.qdrant.client.set_payload(
                    collection_name=settings.COLLECTION_FACES,
                    payload={"cluster_id": c_id},
                    points=chunk,
                )

        # 2. Rauschen / Ungeclusterte Punkte auf None setzen
        for i in range(0, len(noise_points), BATCH_POINTS):
            chunk = noise_points[i : i + BATCH_POINTS]
            self.qdrant.client.set_payload(
                collection_name=settings.COLLECTION_FACES,
                payload={"cluster_id": None},
                points=chunk,
            )

        # 3. Synchronisation in die relationale SQLite-Tabelle für Sub-5ms Frontend-Abfragen
        clusters_to_sync = [
            {
                "cluster_id": c_id,
                "label": cluster_labels.get(c_id),
                "face_count": count,
                "preview_image": f"/faces/clusters/{c_id}/preview",
            }
            for c_id, count in cluster_counts.items()
        ]
        metadata_db.bulk_sync_clusters(clusters_to_sync, preserve_existing_names=False)

        self.invalidate_clusters_cache()

        # Speicher nach Abschluss freigeben
        del point_ids
        del vectors
        del labels
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        return {
            "total_faces": total_faces,
            "clusters_found": len(points_by_cluster),
            "clustered_faces": sum(cluster_counts.values()),
            "noise_faces": len(noise_points),
            "clusters": cluster_counts,
        }

    def get_clusters(self, include_preview: bool = True, include_faces: bool = False) -> List[Dict[str, Any]]:
        """
        Gibt alle gefundenen Personen-Cluster zurück.
        - Liest für die Übersichtsliste primär aus SQLite (< 5 ms Reaktionszeit).
        - Falls SQLite noch leer ist, Fallback auf Qdrant-Aggregation mit anschließendem Sync.
        - include_preview: Wenn True, URL /faces/clusters/{cluster_id}/preview übergeben.
        - include_faces: Wenn True, Gesichts-Details einbetten (für Detailansichten).
        """
        now = time.time()
        if not include_faces:
            if self._clusters_cache is not None and (now - self._cache_timestamp) < 60:
                return self._clusters_cache

            # 1. Primärer Pfad: Blitzschneller Abruf aus SQLite (< 5 ms statt 13,5 s Qdrant-Scroll)
            sqlite_clusters = metadata_db.get_clusters_summary()
            if sqlite_clusters:
                self._clusters_cache = sqlite_clusters
                self._cache_timestamp = now
                return sqlite_clusters

        # 2. Fallback auf vollständige Qdrant-Aggregation falls SQLite noch nicht befüllt ist
        faces = self.fetch_all_faces(batch_size=2000, with_vectors=False)
        clusters_map: Dict[str, Dict[str, Any]] = {}

        for face in faces:
            payload = face["payload"]
            cluster_id = payload.get("cluster_id")
            if not cluster_id:
                continue

            file_path = payload.get("file_path") or payload.get("image_path")
            bbox = payload.get("bbox")
            det_score = payload.get("det_score", 1.0)
            label = payload.get("label")

            if cluster_id not in clusters_map:
                clusters_map[cluster_id] = {
                    "cluster_id": cluster_id,
                    "label": label,
                    "face_count": 0,
                    "faces": [],
                    "preview_image": f"/faces/clusters/{cluster_id}/preview" if include_preview else None,
                }

            if label and not clusters_map[cluster_id]["label"]:
                clusters_map[cluster_id]["label"] = label

            if include_faces:
                orig_w = payload.get("orig_width")
                orig_h = payload.get("orig_height")
                bbox_pct = payload.get("bbox_percent")
                if not bbox_pct and orig_w and orig_h and bbox and len(bbox) == 4:
                    x1, y1, x2, y2 = bbox
                    bbox_pct = {
                        "left": round((x1 / orig_w) * 100, 4),
                        "top": round((y1 / orig_h) * 100, 4),
                        "width": round(((x2 - x1) / orig_w) * 100, 4),
                        "height": round(((y2 - y1) / orig_h) * 100, 4),
                    }

                face_entry = {
                    "face_id": str(face["id"]),
                    "file_path": file_path,
                    "bbox": bbox,
                    "bbox_percent": bbox_pct,
                    "orig_width": orig_w,
                    "orig_height": orig_h,
                    "det_score": det_score,
                }
                clusters_map[cluster_id]["faces"].append(face_entry)

            clusters_map[cluster_id]["face_count"] += 1

        # Sortiere nach Häufigkeit (größte Cluster zuerst)
        sorted_clusters = sorted(clusters_map.values(), key=lambda c: c["face_count"], reverse=True)

        # In SQLite persistieren, damit zukünftige Aufrufe sofort aus SQLite geliefert werden
        try:
            metadata_db.bulk_sync_clusters(sorted_clusters)
        except Exception as e:
            logger.warning("Konnte Cluster-Aggregation nicht in SQLite synchronisieren: %s", e)

        self._clusters_cache = sorted_clusters
        self._cache_timestamp = now
        return sorted_clusters

    def get_cluster_details(self, cluster_id: str) -> Optional[Dict[str, Any]]:
        """Lädt alle Gesichter und Metadaten für ein einzelnes Personen-Cluster effizient on demand."""
        records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[
                    rest_models.FieldCondition(
                        key="cluster_id",
                        match=rest_models.MatchValue(value=cluster_id),
                    )
                ]
            ),
            limit=500,
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            return None

        faces = []
        label: Optional[str] = None
        labeled_at: Optional[str] = None
        labeled_by: Optional[str] = None
        previous_labels: List[str] = []
        curation_status: str = "KI_AUTO"

        try:
            from app.services.metadata_db import metadata_db
            c_info = metadata_db.get_cluster(cluster_id)
            if c_info:
                if c_info.get("name"):
                    label = c_info.get("name")
                labeled_at = c_info.get("labeled_at")
                labeled_by = c_info.get("labeled_by")
                curation_status = c_info.get("curation_status") or ("VERIFIED" if label else "KI_AUTO")
                raw_prev = c_info.get("previous_labels")
                if raw_prev:
                    if isinstance(raw_prev, str):
                        try:
                            previous_labels = json.loads(raw_prev)
                        except Exception:
                            previous_labels = [raw_prev]
                    elif isinstance(raw_prev, list):
                        previous_labels = raw_prev
        except Exception:
            pass

        from app.core.security import resolve_archive_path

        for r in records:
            p = r.payload or {}
            f_label = p.get("label") or label
            if not labeled_at and p.get("labeled_at"):
                labeled_at = p.get("labeled_at")
            if not labeled_by and p.get("labeled_by"):
                labeled_by = p.get("labeled_by")
            if not previous_labels and p.get("previous_labels"):
                previous_labels = list(p.get("previous_labels"))

            raw_path = p.get("file_path") or p.get("image_path")
            file_path = str(resolve_archive_path(raw_path)) if raw_path else None
            bbox = p.get("bbox")

            orig_w = p.get("orig_width")
            orig_h = p.get("orig_height")
            bbox_pct = p.get("bbox_percent")
            if not bbox_pct and bbox and len(bbox) == 4:
                if (not orig_w or not orig_h) and file_path:
                    try:
                        from PIL import Image
                        with Image.open(file_path) as im:
                            orig_w, orig_h = im.size
                    except Exception:
                        pass
                if orig_w and orig_h:
                    x1, y1, x2, y2 = bbox
                    bbox_pct = {
                        "left": round((x1 / orig_w) * 100, 4),
                        "top": round((y1 / orig_h) * 100, 4),
                        "width": round(((x2 - x1) / orig_w) * 100, 4),
                        "height": round(((y2 - y1) / orig_h) * 100, 4),
                    }

            faces.append({
                "face_id": str(r.id),
                "file_path": file_path or raw_path,
                "bbox": bbox,
                "bbox_percent": bbox_pct,
                "orig_width": orig_w,
                "orig_height": orig_h,
                "det_score": p.get("det_score", 1.0),
                "cluster_id": p.get("cluster_id") or cluster_id,
                "label": f_label,
            })

        return {
            "cluster_id": cluster_id,
            "label": label,
            "face_count": len(faces),
            "preview_image": f"/faces/clusters/{cluster_id}/preview",
            "faces": faces,
            "labeled_at": labeled_at,
            "labeled_by": labeled_by,
            "previous_labels": previous_labels,
            "curation_status": curation_status,
        }

    def generate_fallback_avatar_svg(self, label: Optional[str] = None, cluster_id: str = "") -> bytes:
        """Erzeugt ein responsives, stilvolles SVG-Ersatzporträt (Slate & Amber) bei Offline-Dateien."""
        svg = """<svg xmlns="http://www.w3.org/2000/svg" width="160" height="160" viewBox="0 0 160 160">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1e293b"/>
      <stop offset="100%" stop-color="#090d16"/>
    </linearGradient>
  </defs>
  <rect width="160" height="160" rx="80" fill="url(#bgGrad)"/>
  <circle cx="80" cy="80" r="76" fill="none" stroke="#f59e0b" stroke-width="2.5" stroke-opacity="0.45"/>
  <path d="M80 72c12.15 0 22-9.85 22-22s-9.85-22-22-22-22 9.85-22 22 9.85 22 22 22zm0 11c-16.5 0-50 8.3-50 25v13h100v-13c0-16.7-33.5-25-50-25z" fill="#f59e0b" fill-opacity="0.85"/>
</svg>"""
        return svg.encode("utf-8")

    def get_cluster_preview_bytes(self, cluster_id: str) -> Optional[bytes]:
        """Liefert die WebP/JPEG-Bytes des Vorschaubildes eines Clusters oder ein elegantes Fallback-SVG."""
        from app.services.thumbnail_service import thumbnail_service
        from app.core.security import resolve_archive_path
        records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[
                    rest_models.FieldCondition(
                        key="cluster_id",
                        match=rest_models.MatchValue(value=cluster_id),
                    )
                ]
            ),
            limit=8,
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            return self.generate_fallback_avatar_svg(None, cluster_id)

        cluster_label = None
        for r in records:
            p = r.payload or {}
            if not cluster_label and p.get("label"):
                cluster_label = p.get("label")

            file_path = p.get("file_path") or p.get("image_path")
            bbox = p.get("bbox")
            if not file_path or not bbox:
                continue

            path = resolve_archive_path(file_path)
            if path.is_file():
                crop_bytes = thumbnail_service.get_or_create_face_crop(path, bbox=bbox, target_size=160)
                if crop_bytes:
                    return crop_bytes

        # Falls keine der Bilddateien lokal erreichbar ist (z. B. unmounted NAS)
        return self.generate_fallback_avatar_svg(cluster_label, cluster_id)


    def label_cluster(self, cluster_id: str, label: str, labeled_by: Optional[str] = None) -> int:
        """
        Weist allen Gesichtern eines Personen-Clusters einen Klarnamen zu.
        Aktualisiert den Payload in Qdrant (sowohl in archive_faces als auch in archive_images)
        inklusive Revisionsdaten (labeled_at, labeled_by, previous_labels, curation_status).
        """
        clean_label = label.strip()

        # Suche alle Punkte des Clusters
        records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[
                    rest_models.FieldCondition(
                        key="cluster_id",
                        match=rest_models.MatchValue(value=cluster_id),
                    )
                ]
            ),
            limit=10000,
            with_payload=True,
            with_vectors=False,
        )

        point_ids = [r.id for r in records]
        if not point_ids:
            return 0

        now_iso = datetime.now().isoformat()
        curator_user = labeled_by or "curator"

        # Vorherige Labels sammeln
        cluster_prev_labels: List[str] = []
        for r in records:
            p = r.payload or {}
            existing_lbl = (p.get("label") or "").strip()
            existing_prev = p.get("previous_labels") or []
            if isinstance(existing_prev, list):
                for prev in existing_prev:
                    if prev and prev not in cluster_prev_labels:
                        cluster_prev_labels.append(prev)
            if existing_lbl and existing_lbl != clean_label and existing_lbl not in cluster_prev_labels:
                cluster_prev_labels.append(existing_lbl)

        # 1. Label & Revisionsdaten in archive_faces aktualisieren
        self.qdrant.client.set_payload(
            collection_name=settings.COLLECTION_FACES,
            payload={
                "label": clean_label,
                "curation_status": "VERIFIED",
                "labeled_at": now_iso,
                "labeled_by": curator_user,
                "previous_labels": cluster_prev_labels,
            },
            points=point_ids,
        )

        # 2. Zugehörige Bilder in archive_images ermitteln und deren Personen-Liste synchronisieren
        parent_img_ids = {
            r.payload.get("parent_image_id")
            for r in records
            if r.payload and r.payload.get("parent_image_id")
        }
        self._sync_parent_images_persons(parent_img_ids)

        logger.info(
            "Cluster '%s' mit Label '%s' versehen (%d Gesichter, %d Bilder aktualisiert, Bearbeiter: %s).",
            cluster_id,
            clean_label,
            len(point_ids),
            len(parent_img_ids),
            curator_user,
        )
        # In SQLite persistieren für sofortige Verfügbarkeit in get_clusters() inkl. Revisionsdaten
        try:
            metadata_db.upsert_cluster(
                cluster_id,
                name=clean_label,
                face_count=len(point_ids),
                labeled_at=now_iso,
                labeled_by=curator_user,
                previous_labels=cluster_prev_labels,
                curation_status="VERIFIED",
            )
        except Exception as e:
            logger.warning("Konnte Cluster-Label nicht in SQLite synchronisieren: %s", e)

        self.invalidate_clusters_cache()
        return len(point_ids)

    def label_face(self, face_id: str, label: str, labeled_by: Optional[str] = None) -> Dict[str, Any]:
        """
        Weist einem spezifischen Gesicht (face_id) einen Klarnamen zu.
        Falls das Gesicht bereits einem Cluster angehört, wird das gesamte Cluster benannt.
        Falls das Gesicht noch keinem Cluster angehört (z. B. Einzelfoto oder Rauschen),
        wird ein neues Cluster erzeugt und die Metadaten synchronisiert.
        """
        clean_label = label.strip()
        if not clean_label:
            raise ValueError("Klarname darf nicht leer sein.")

        records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[
                    rest_models.HasIdCondition(has_id=[face_id])
                ]
            ),
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            raise ValueError(f"Gesichtspunkt '{face_id}' nicht gefunden.")

        payload = records[0].payload or {}
        cluster_id = payload.get("cluster_id")
        now_iso = datetime.now().isoformat()
        curator_user = labeled_by or "curator"

        if cluster_id:
            count = self.label_cluster(cluster_id=cluster_id, label=clean_label, labeled_by=curator_user)
            return {
                "status": "success",
                "face_id": face_id,
                "cluster_id": cluster_id,
                "label": clean_label,
                "curation_status": "VERIFIED",
                "labeled_at": now_iso,
                "labeled_by": curator_user,
                "updated_faces": count,
            }
        else:
            # Neues Cluster für dieses Einzelgesicht erzeugen
            new_cid = f"cluster_{str(face_id).replace('-', '')[:10]}"
            existing_lbl = (payload.get("label") or "").strip()
            prev_labels = list(payload.get("previous_labels") or [])
            if existing_lbl and existing_lbl != clean_label and existing_lbl not in prev_labels:
                prev_labels.append(existing_lbl)

            self.qdrant.client.set_payload(
                collection_name=settings.COLLECTION_FACES,
                payload={
                    "cluster_id": new_cid,
                    "label": clean_label,
                    "curation_status": "VERIFIED",
                    "labeled_at": now_iso,
                    "labeled_by": curator_user,
                    "previous_labels": prev_labels,
                },
                points=[face_id],
            )
            parent_img_id = payload.get("parent_image_id")
            if parent_img_id:
                self._sync_parent_images_persons({parent_img_id})

            try:
                metadata_db.upsert_cluster(
                    new_cid,
                    name=clean_label,
                    face_count=1,
                    labeled_at=now_iso,
                    labeled_by=curator_user,
                    previous_labels=prev_labels,
                    curation_status="VERIFIED",
                )
            except Exception as e:
                logger.warning("Konnte neues Einzel-Cluster nicht in SQLite speichern: %s", e)

            self.invalidate_clusters_cache()
            return {
                "status": "success",
                "face_id": face_id,
                "cluster_id": new_cid,
                "label": clean_label,
                "curation_status": "VERIFIED",
                "labeled_at": now_iso,
                "labeled_by": curator_user,
                "previous_labels": prev_labels,
                "updated_faces": 1,
            }

    def _sync_parent_images_persons(self, parent_img_ids: Set[str]) -> None:
        """
        Synchronisiert das 'persons'-Feld in archive_images für eine Menge von Elternbildern
        anhand aller verbleibenden gelabelten Gesichter in archive_faces.
        """
        for img_id in parent_img_ids:
            try:
                img_faces, _ = self.qdrant.client.scroll(
                    collection_name=settings.COLLECTION_FACES,
                    scroll_filter=rest_models.Filter(
                        must=[
                            rest_models.FieldCondition(
                                key="parent_image_id",
                                match=rest_models.MatchValue(value=img_id),
                            )
                        ]
                    ),
                    limit=100,
                    with_payload=True,
                    with_vectors=False,
                )
                distinct_labels = sorted(list({
                    f.payload.get("label").strip()
                    for f in img_faces
                    if f.payload and f.payload.get("label") and f.payload.get("label").strip()
                }))
                self.qdrant.client.set_payload(
                    collection_name=settings.COLLECTION_IMAGES,
                    payload={"persons": distinct_labels},
                    points=[img_id],
                )

                # Automatisches Synchronisieren des XMP-Sidecars nach GLAM-Archivstandard
                try:
                    from app.services.xmp_service import xmp_service
                    img_records = self.qdrant.client.retrieve(
                        collection_name=settings.COLLECTION_IMAGES,
                        ids=[img_id],
                        with_payload=True
                    )
                    if img_records and img_records[0].payload:
                        p = img_records[0].payload
                        fp = p.get("file_path") or p.get("image_path")
                        if fp:
                            xmp_service.write_sidecar(
                                image_path=fp,
                                title=p.get("title"),
                                creator=p.get("creator"),
                                date=p.get("date"),
                                signature=p.get("signature"),
                                description=p.get("description"),
                                persons=distinct_labels,
                            )
                except Exception as xmp_err:
                    logger.debug("Automatisches XMP-Sidecar Schreiben übersprungen: %s", xmp_err)

            except Exception as e:
                logger.warning("Konnte Elternbild %s nicht mit Personenliste aktualisieren: %s", img_id, e)

    def remove_face_from_cluster(self, face_id: str) -> bool:
        """
        Entfernt ein Gesicht aus einem Personen-Cluster (Ausschluss / 'Nicht diese Person').
        Löscht cluster_id und label aus dem Qdrant-Payload und synchronisiert das Elternbild.
        """
        records = self.qdrant.client.retrieve(
            collection_name=settings.COLLECTION_FACES,
            ids=[face_id],
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            return False

        point = records[0]
        payload = point.payload or {}
        parent_img_id = payload.get("parent_image_id")
        old_cluster = payload.get("cluster_id")

        # Aus Cluster entfernen: cluster_id und label aus dem Payload löschen
        self.qdrant.client.delete_payload(
            collection_name=settings.COLLECTION_FACES,
            keys=["cluster_id", "label"],
            points=[face_id],
        )

        if parent_img_id:
            self._sync_parent_images_persons({parent_img_id})

        logger.info("Gesicht %s aus Cluster '%s' entfernt.", face_id, old_cluster)
        if old_cluster:
            try:
                cluster_info = metadata_db.get_cluster(old_cluster)
                if cluster_info and cluster_info.get("face_count"):
                    new_count = max(0, cluster_info["face_count"] - 1)
                    metadata_db.upsert_cluster(old_cluster, face_count=new_count)
            except Exception as e:
                logger.debug("Konnte face_count in SQLite nicht dekrementieren: %s", e)

        self.invalidate_clusters_cache()
        return True

    def merge_clusters(
        self,
        source_cluster_id: str,
        target_cluster_id: str,
        target_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Führt zwei Personen-Cluster zusammen:
        - Weist allen Gesichtern von source_cluster_id die target_cluster_id zu.
        - Bestimmt ein konsolidiertes Label (target_label, Ziel-Label oder Quell-Label).
        - Aktualisiert das Label für alle Gesichter im zusammengeführten Ziel-Cluster.
        - Synchronisiert die Personen-Metadaten aller betroffenen Elternbilder in archive_images.
        """
        if source_cluster_id == target_cluster_id:
            return {"status": "error", "message": "Quell- und Zielcluster dürfen nicht identisch sein.", "merged_count": 0}

        # Alle Gesichter des Quell-Clusters laden
        source_records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[rest_models.FieldCondition(key="cluster_id", match=rest_models.MatchValue(value=source_cluster_id))]
            ),
            limit=10000,
            with_payload=True,
            with_vectors=False,
        )
        if not source_records:
            return {"status": "not_found", "merged_count": 0}

        source_point_ids = [r.id for r in source_records]

        # Alle Gesichter des Ziel-Clusters laden
        target_records, _ = self.qdrant.client.scroll(
            collection_name=settings.COLLECTION_FACES,
            scroll_filter=rest_models.Filter(
                must=[rest_models.FieldCondition(key="cluster_id", match=rest_models.MatchValue(value=target_cluster_id))]
            ),
            limit=10000,
            with_payload=True,
            with_vectors=False,
        )
        target_point_ids = [r.id for r in target_records]

        # Konsolidiertes Label bestimmen
        final_label = None
        if target_label and target_label.strip():
            final_label = target_label.strip()
        else:
            # 1. Prüfe ob Ziel-Cluster bereits ein Label hat
            for r in target_records:
                l = (r.payload or {}).get("label")
                if l and l.strip():
                    final_label = l.strip()
                    break
            # 2. Falls nicht, prüfe ob Quell-Cluster ein Label hatte
            if not final_label:
                for r in source_records:
                    l = (r.payload or {}).get("label")
                    if l and l.strip():
                        final_label = l.strip()
                        break

        # Quell-Punkte auf Ziel-Cluster aktualisieren
        source_payload: Dict[str, Any] = {"cluster_id": target_cluster_id}
        if final_label:
            source_payload["label"] = final_label
        self.qdrant.client.set_payload(
            collection_name=settings.COLLECTION_FACES,
            payload=source_payload,
            points=source_point_ids,
        )

        # Falls ein final_label vorliegt, auch alle bestehenden Ziel-Punkte aktualisieren
        if final_label and target_point_ids:
            self.qdrant.client.set_payload(
                collection_name=settings.COLLECTION_FACES,
                payload={"label": final_label},
                points=target_point_ids,
            )

        # Alle betroffenen Elternbilder sammeln und synchronisieren
        affected_parent_ids = set()
        for r in source_records + target_records:
            pid = (r.payload or {}).get("parent_image_id")
            if pid:
                affected_parent_ids.add(pid)

        self._sync_parent_images_persons(affected_parent_ids)

        logger.info(
            "Cluster '%s' (%d Gesichter) erfolgreich in '%s' zusammengeführt (Label: '%s', %d Bilder aktualisiert).",
            source_cluster_id,
            len(source_point_ids),
            target_cluster_id,
            final_label,
            len(affected_parent_ids),
        )

        # In SQLite Quell-Cluster löschen und Ziel-Cluster mit neuem Zähler/Label aktualisieren
        try:
            metadata_db.delete_cluster(source_cluster_id)
            total_faces = len(source_point_ids) + len(target_point_ids)
            metadata_db.upsert_cluster(target_cluster_id, name=final_label, face_count=total_faces)
        except Exception as e:
            logger.warning("Konnte Cluster-Merge nicht in SQLite synchronisieren: %s", e)

        self.invalidate_clusters_cache()

        return {
            "status": "success",
            "merged_count": len(source_point_ids),
            "source_cluster_id": source_cluster_id,
            "target_cluster_id": target_cluster_id,
            "total_faces": len(source_point_ids) + len(target_point_ids),
            "label": final_label,
            "affected_images": len(affected_parent_ids),
        }

    def sync_cluster_labels_with_qdrant(self) -> Dict[str, Any]:
        """
        Liest alle in Qdrant (archive_faces) gespeicherten Klarnamen aus und
        gleicht die relationale SQLite-Tabelle clusters damit ab.
        Stellt sicher, dass nach Neuberechnungen oder Restarts keine verschobenen
        oder veralteten Namen in der Übersichtskarte angezeigt werden.
        """
        logger.info("Starte Konsistenzprüfung und Synchronisation der Personen-Labels zwischen Qdrant und SQLite...")
        offset = None
        all_labeled = []
        flt = rest_models.Filter(
            must_not=[
                rest_models.IsEmptyCondition(is_empty=rest_models.PayloadField(key="label")),
                rest_models.IsNullCondition(is_null=rest_models.PayloadField(key="label")),
            ]
        )
        while True:
            pts, next_offset = self.qdrant.client.scroll(
                collection_name=settings.COLLECTION_FACES,
                scroll_filter=flt,
                limit=2000,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            all_labeled.extend(pts)
            if not next_offset:
                break
            offset = next_offset

        from collections import Counter, defaultdict
        person_to_cluster_counts: Dict[str, Counter] = defaultdict(Counter)
        for p in all_labeled:
            cid = p.payload.get("cluster_id")
            lbl = p.payload.get("label")
            if cid and lbl and str(lbl).strip():
                person_to_cluster_counts[str(lbl).strip()][cid] += 1

        # Jede benannte Person darf systemweit exakt EINEM Haupt-Cluster zugeordnet werden!
        cluster_to_label: Dict[str, str] = {}
        for person, c_counts in person_to_cluster_counts.items():
            best_cid, count = c_counts.most_common(1)[0]
            cluster_to_label[best_cid] = person

        metadata_db.sync_exact_cluster_labels(cluster_to_label)
        self.invalidate_clusters_cache()
        logger.info(
            "Synchronisation der Personen-Labels abgeschlossen: %d Cluster synchronisiert (%s).",
            len(cluster_to_label),
            ", ".join([f"{cid}: {lbl}" for cid, lbl in cluster_to_label.items()]),
        )
        return {
            "status": "success",
            "labeled_clusters_count": len(cluster_to_label),
            "clusters": cluster_to_label,
        }

