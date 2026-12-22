"""
Regressionstests für PSO-Freigabe Phase 1 (P0-Blocker):
1. Keine hardcodierten Klartext-Passwörter oder statischen Secret-Keys in config.py.
2. Qdrant lokal auf 127.0.0.1, gepinntes Image, API-Key und Memory-Limits.
3. Durchgängige Auth- & RBAC-Absicherung inkl. AUTH_LESESAAL_ANONYMOUS=False.
4. Biometrie-Schutz (§ 11 KDG): search_faces_by_image nur für Kurator, /network/* respektiert
   ENABLE_FACE_RECOGNITION, XMP-Exporte blenden KI_AUTO-Regionen für Viewer aus.
"""

import io
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.core.config import settings
from app.api.deps import get_network_service, get_qdrant_service


def test_no_hardcoded_credentials_in_config():
    config_py = Path("app/core/config.py").read_text(encoding="utf-8")

    for forbidden in ("archivadmin2026", "kurator2026", "lesesaal2026", "historisches-archiv-geheimer-schluessel-2026"):
        assert forbidden not in config_py, f"'{forbidden}' darf nicht in app/core/config.py stehen"

    assert settings.AUTH_DEFAULT_ADMIN_PASSWORD is None
    assert settings.AUTH_DEFAULT_CURATOR_PASSWORD is None
    assert settings.AUTH_DEFAULT_VIEWER_PASSWORD is None


def test_qdrant_deployment_hardening():
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    start_sh = Path("start_qdrant.sh").read_text(encoding="utf-8")

    assert "qdrant/qdrant:latest" not in compose
    assert "127.0.0.1:6333:6333" in compose
    assert "127.0.0.1:6334:6334" in compose
    assert "QDRANT__SERVICE__API_KEY" in compose
    assert "mem_limit: 16g" in compose
    assert "memswap_limit: 24g" in compose

    assert "qdrant/qdrant:latest" not in start_sh
    assert "127.0.0.1:6333:6333" in start_sh
    assert "127.0.0.1:6334:6334" in start_sh
    assert "QDRANT__SERVICE__API_KEY" in start_sh
    assert "--memory=16g" in start_sh
    assert "--memory-swap=24g" in start_sh


def test_anonymous_disabled_blocks_all_read_and_export_endpoints(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_LESESAAL_ANONYMOUS", False)
    client = TestClient(app)

    get_endpoints = [
        "/images/serve?path=/data/nonexistent.jpg",
        "/images/xmp?path=/data/nonexistent.jpg",
        "/images/variants?path=/data/nonexistent.jpg",
        "/images/export?path=/data/nonexistent.jpg",
        "/archive/variant-clusters",
        "/api/iiif/abc/info.json",
        "/api/iiif/abc",
        "/api/iiif/abc/full/max/0/default.jpg",
        "/search/semantic?q=altar",
        "/search/facets",
        "/search/similar?image_path=/data/nonexistent.jpg",
        "/api/fixity/status",
        "/api/fixity/premis?path=/data/nonexistent.jpg",
        "/thesaurus/categories",
        "/thesaurus/terms",
        "/thesaurus/expand?q=altar",
        "/thesaurus/suggest?prefix=a",
        "/thesaurus/authorities?q=kelch",
        "/api/archive/registered-folders",
        "/api/archive/index-progress",
        "/api/archive/batches",
        "/api/system/health",
        "/api/system/collections",
        "/api/system/thumbnail-cache/stats",
        "/api/system/iiif-cache/stats",
        "/network/person/cluster_1/co-occurrences",
        "/network/person/cluster_1/graph",
        "/network/shared-images?person_a=cluster_1&person_b=cluster_2",
    ]
    for url in get_endpoints:
        res = client.get(url, follow_redirects=False)
        assert res.status_code == 401, f"GET {url} erwartete 401, bekam {res.status_code}"

    post_endpoints = [
        ("/export/findbuch-csv", {"items": [{"file_path": "/data/a.jpg"}]}),
        ("/export/ead-xml", {"items": [{"file_path": "/data/a.jpg"}]}),
        ("/export/lido-xml", {"items": [{"file_path": "/data/a.jpg"}]}),
        ("/export/xmp-zip", {"items": [{"file_path": "/data/a.jpg"}]}),
        ("/export/pdf", {"items": [{"file_path": "/data/a.jpg"}]}),
        ("/api/fixity/premis/export", {"paths": ["/data/a.jpg"]}),
    ]
    for url, payload in post_endpoints:
        res = client.post(url, json=payload)
        assert res.status_code == 401, f"POST {url} erwartete 401, bekam {res.status_code}"


def test_face_search_and_network_biometrics_guards(auth_headers, monkeypatch):
    mock_net = MagicMock()
    mock_net.get_co_occurrences.return_value = []
    mock_net.get_network_graph.return_value = {"nodes": [], "edges": []}
    mock_net.get_shared_images.return_value = []
    app.dependency_overrides[get_network_service] = lambda: mock_net

    try:
        client = TestClient(app)

        # Bei deaktivierter Biometrie -> 403 selbst für Kurator
        monkeypatch.setattr(settings, "ENABLE_FACE_RECOGNITION", False)
        assert client.get("/network/person/cluster_1/co-occurrences", headers=auth_headers["curator"]).status_code == 403
        assert client.get("/network/person/cluster_1/graph", headers=auth_headers["curator"]).status_code == 403
        assert client.get("/network/shared-images?person_a=cluster_1&person_b=cluster_2", headers=auth_headers["curator"]).status_code == 403

        # Bei aktivierter Biometrie -> search_faces_by_image sperrt Viewer (403) vor Modell-Initialisierung
        monkeypatch.setattr(settings, "ENABLE_FACE_RECOGNITION", True)
        assert client.post("/search/faces/by-image", headers=auth_headers["viewer"]).status_code == 403
        assert client.get("/network/person/cluster_1/co-occurrences", headers=auth_headers["curator"]).status_code == 200
    finally:
        app.dependency_overrides.pop(get_network_service, None)


def test_xmp_export_filters_unverified_regions_for_viewer(auth_headers):
    test_img = Path("data/test_phase1_xmp_filter.jpg")
    test_img.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (600, 400), color="gray").save(test_img)

    mock_qdrant = MagicMock()
    img_record = MagicMock()
    img_record.payload = {
        "file_path": str(test_img.resolve()),
        "title": "Testfoto",
        "persons": ["Bischof Johann", "Unbestätigter Kandidat"],
    }
    face_verified = MagicMock()
    face_verified.payload = {
        "label": "Bischof Johann",
        "bbox": [50, 50, 150, 150],
        "orig_width": 600,
        "orig_height": 400,
        "curation_status": "VERIFIED",
    }
    face_unverified = MagicMock()
    face_unverified.payload = {
        "label": "Unbestätigter Kandidat",
        "bbox": [250, 50, 350, 150],
        "orig_width": 600,
        "orig_height": 400,
        "curation_status": "KI_AUTO",
    }

    def scroll_side_effect(collection_name, **kwargs):
        if collection_name == settings.COLLECTION_IMAGES:
            return ([img_record], None)
        if collection_name == settings.COLLECTION_FACES:
            return ([face_verified, face_unverified], None)
        return ([], None)

    mock_qdrant.client.scroll.side_effect = scroll_side_effect
    app.dependency_overrides[get_qdrant_service] = lambda: mock_qdrant

    try:
        client = TestClient(app)

        # GET /images/xmp als Viewer
        res_v = client.get(f"/images/xmp?path={test_img.resolve()}", headers=auth_headers["viewer"])
        assert res_v.status_code == 200
        assert "Bischof Johann" in res_v.text
        assert "Unbestätigter Kandidat" not in res_v.text
        assert "KI_AUTO" not in res_v.text

        # GET /images/xmp als Kurator
        res_c = client.get(f"/images/xmp?path={test_img.resolve()}", headers=auth_headers["curator"])
        assert res_c.status_code == 200
        assert "Bischof Johann" in res_c.text
        assert "Unbestätigter Kandidat" in res_c.text
        assert "KI_AUTO" in res_c.text

        # POST /export/xmp-zip als Viewer
        zip_req = {
            "items": [
                {
                    "file_path": str(test_img.resolve()),
                    "file_name": test_img.name,
                    "title": "Testfoto",
                    "persons": ["Bischof Johann", "Unbestätigter Kandidat"],
                }
            ]
        }
        res_zip_v = client.post("/export/xmp-zip", json=zip_req, headers=auth_headers["viewer"])
        assert res_zip_v.status_code == 200
        with zipfile.ZipFile(io.BytesIO(res_zip_v.content), "r") as zf:
            xml_text = zf.read(zf.namelist()[0]).decode("utf-8")
        assert "Bischof Johann" in xml_text
        assert "Unbestätigter Kandidat" not in xml_text
        assert "KI_AUTO" not in xml_text

        # POST /export/xmp-zip als Kurator
        res_zip_c = client.post("/export/xmp-zip", json=zip_req, headers=auth_headers["curator"])
        assert res_zip_c.status_code == 200
        with zipfile.ZipFile(io.BytesIO(res_zip_c.content), "r") as zf:
            xml_text_c = zf.read(zf.namelist()[0]).decode("utf-8")
        assert "Unbestätigter Kandidat" in xml_text_c
    finally:
        app.dependency_overrides.pop(get_qdrant_service, None)
        test_img.unlink(missing_ok=True)
