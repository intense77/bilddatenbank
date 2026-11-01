"""
Archiv-Services Paket.
Verwendet PEP 562 (Lazy Imports) zur Entkopplung leichtgewichtiger Metadaten- & Exportdienste
von schwergewichtigen ML-Frameworks (PyTorch, ONNX, InsightFace).
"""

__all__ = [
    "QdrantService",
    "ClipService",
    "FaceService",
    "IndexingService",
    "ClusteringService",
    "OcrService",
    "ocr_service",
]


def __getattr__(name: str):
    if name == "QdrantService":
        from app.services.qdrant_service import QdrantService
        return QdrantService
    elif name == "ClipService":
        from app.services.clip_service import ClipService
        return ClipService
    elif name == "FaceService":
        from app.services.face_service import FaceService
        return FaceService
    elif name == "IndexingService":
        from app.services.indexing_service import IndexingService
        return IndexingService
    elif name == "ClusteringService":
        from app.services.clustering_service import ClusteringService
        return ClusteringService
    elif name in ("OcrService", "ocr_service"):
        from app.services.ocr_service import OcrService, ocr_service
        return OcrService if name == "OcrService" else ocr_service
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
