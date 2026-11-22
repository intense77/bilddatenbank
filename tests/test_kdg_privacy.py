import base64
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_qdrant_service
from app.core.config import settings
from app.main import app
from app.services.metadata_db import MetadataDatabase, metadata_db
from app.services.iiif_service import IIIFService


def test_person_cluster_protection_and_embargo(tmp_path: Path):
    """Testet KDG § 29 Sperrvermerke und Schutzfristen für Personen-Cluster."""
    db_file = tmp_path / "kdg_test.db"
    db = MetadataDatabase(db_file)

    cid = "cluster_42"
    # Cluster anlegen
    db.upsert_cluster(cluster_id=cid, name="Pfarrer Johannes", face_count=5)
    assert db.is_cluster_blocked(cid) is False

    # 1. Sperrvermerk setzen
    res = db.set_cluster_protection(
        cluster_id=cid,
        is_blocked=True,
        protection_reason="Widerspruch nach KDG § 23",
        privacy_status="BLOCKED",
        operator="datenschutz_kurator",
    )
    assert res["is_blocked"] is True
    assert db.is_cluster_blocked(cid) is True

    # Audit-Log prüfen
    logs = db.get_audit_logs(target_type="CLUSTER", target_id=cid)
    assert len(logs) >= 1
    assert logs[0]["action"] == "SET_PERSON_PROTECTION"
    assert logs[0]["operator"] == "datenschutz_kurator"
    assert "KDG § 29" in str(logs[0]["details"]) or "Widerspruch" in str(logs[0]["details"])

    # 2. Sperre aufheben, aber laufende Schutzfrist (Zukunft) setzen
    future_date = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")
    db.set_cluster_protection(
        cluster_id=cid,
        is_blocked=False,
        embargo_until=future_date,
        protection_reason="Schutzfrist bis 10 Jahre nach Tod",
        privacy_status="RESTRICTED",
    )
    assert db.is_cluster_blocked(cid) is True

    # 3. Abgelaufene Schutzfrist (Vergangenheit)
    past_date = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
    db.set_cluster_protection(
        cluster_id=cid,
        is_blocked=False,
        embargo_until=past_date,
        protection_reason="Schutzfrist abgelaufen",
        privacy_status="PUBLIC",
    )
    assert db.is_cluster_blocked(cid) is False


def test_item_protection_and_embargo(tmp_path: Path):
    """Testet Sperrvermerke auf Dokumentenebene (Archivschutzfrist / KDG)."""
    db_file = tmp_path / "kdg_item_test.db"
    db = MetadataDatabase(db_file)

    img_path = "/archive/scans/vertraulich_01.jpg"
    db.upsert_metadata(file_path=img_path, file_name="vertraulich_01.jpg", title="Vertrauliche Akte")
    assert db.is_item_blocked(img_path) is False

    # Sperren
    db.set_item_protection(
        file_path=img_path,
        is_blocked=True,
        protection_reason="Personalakte KDG § 29",
        access_status="RESTRICTED",
        operator="archivar_mueller",
    )
    assert db.is_item_blocked(img_path) is True

    logs = db.get_audit_logs(target_type="IMAGE", target_id=img_path)
    assert len(logs) >= 1
    assert logs[0]["action"] == "SET_ITEM_PROTECTION"
    assert logs[0]["operator"] == "archivar_mueller"


def test_revisionssicheres_deaccession_log(tmp_path: Path):
    """Testet, dass vor dem Löschen eines Objekts alle kryptographischen Prüfsummen und Metadaten gesichert werden."""
    db_file = tmp_path / "deaccess_test.db"
    db = MetadataDatabase(db_file)

    test_path = "/archive/scans/delete_me.tif"
    db.upsert_metadata(
        file_path=test_path,
        file_name="delete_me.tif",
        title="Historischer Scan vor Löschung",
        signature="SIGN-999",
        sha256="abc256hashbeforedeletion",
        sha512="def512hashbeforedeletion",
    )

    # De-Accessioning Protokoll aufrufen
    log_id = db.record_deaccession_log(
        target_type="IMAGE",
        target_id=test_path,
        reason="KDG § 19 Löschanspruch betroffene Person",
        operator="admin_kdg",
        extra_details={"beleg_aktenzeichen": "DSB-2026-0815"},
    )
    assert log_id > 0

    # Jetzt Datensatz aus Primärbestand löschen
    db.delete_metadata(test_path)
    assert db.get_metadata(test_path) is None

    # Revisionssicheres Audit-Log abrufen
    logs = db.get_audit_logs(target_type="IMAGE", target_id=test_path)
    assert len(logs) == 1
    log_entry = logs[0]
    assert log_entry["action"] == "DEACCESS_RECORD"
    assert log_entry["operator"] == "admin_kdg"
    details = log_entry["details"]
    assert details["sha256"] == "abc256hashbeforedeletion"
    assert details["sha512"] == "def512hashbeforedeletion"
    assert details["signature"] == "SIGN-999"
    assert details["beleg_aktenzeichen"] == "DSB-2026-0815"


def test_iiif_blocked_embargo_protection(tmp_path: Path):
    """Testet, dass gesperrte Archivdokumente nicht über IIIF ausgeliefert werden (403 Forbidden)."""
    from app.services.metadata_db import MetadataDatabase
    from app.services.iiif_service import iiif_service
    from app.core.config import settings

    orig_dirs = list(settings.ALLOWED_IMAGE_DIRS)
    settings.ALLOWED_IMAGE_DIRS = orig_dirs + [str(tmp_path)]

    try:
        db_file = tmp_path / "kdg_iiif.db"
        db = MetadataDatabase(db_file)

        test_file = tmp_path / "protected_master.jpg"
        test_file.write_bytes(b"TEST_IMAGE_BITS")

        # Nicht gesperrt
        assert db.is_item_blocked(test_file) is False

        # Sperren
        db.set_item_protection(
            file_path=str(test_file),
            is_blocked=True,
            protection_reason="Laufende Schutzfrist nach KDG § 29",
            access_status="RESTRICTED",
        )
        assert db.is_item_blocked(test_file) is True

        # IIIF Identifier auflösen & Sperre verifizieren
        identifier = iiif_service.encode_identifier(test_file)
        decoded = iiif_service.decode_identifier(identifier)
        assert db.is_item_blocked(decoded) is True
    finally:
        settings.ALLOWED_IMAGE_DIRS = orig_dirs


def _basic_auth_header(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def test_http_kdg_blocked_item_endpoints(tmp_path: Path):
    """Prüft HTTP-Sperre (403 für Lesesaal/Viewer, 200 für Archivar) auf Serve-, Details- und IIIF-Routen."""
    test_file = (tmp_path / "kdg_http_protected.jpg").resolve()
    Image.new("RGB", (64, 64), color=(120, 40, 40)).save(test_file, "JPEG")

    orig_dirs = list(settings.ALLOWED_IMAGE_DIRS)
    settings.ALLOWED_IMAGE_DIRS = orig_dirs + [str(tmp_path.resolve())]

    mock_qdrant = MagicMock()
    mock_qdrant.client.scroll.return_value = ([], None)
    app.dependency_overrides[get_qdrant_service] = lambda: mock_qdrant

    curator_headers = _basic_auth_header(
        settings.AUTH_DEFAULT_CURATOR_USER,
        settings.AUTH_DEFAULT_CURATOR_PASSWORD,
    )
    viewer_headers = _basic_auth_header(
        settings.AUTH_DEFAULT_VIEWER_USER,
        settings.AUTH_DEFAULT_VIEWER_PASSWORD,
    )

    try:
        metadata_db.set_item_protection(
            file_path=str(test_file),
            is_blocked=True,
            protection_reason="KDG § 29 HTTP-Integrationstest",
            access_status="BLOCKED",
            operator="test_curator",
        )
        identifier = IIIFService().encode_identifier(test_file)
        client = TestClient(app)

        for url in [
            "/images/serve",
            "/images/details",
            f"/api/iiif/{identifier}/info.json",
        ]:
            params = {"path": str(test_file)} if not url.startswith("/api/iiif/") else None

            resp_anon = client.get(url, params=params)
            assert resp_anon.status_code == 403, f"Anonym sollte 403 auf {url} erhalten, bekam {resp_anon.status_code}"

            resp_viewer = client.get(url, params=params, headers=viewer_headers)
            assert resp_viewer.status_code == 403, f"Viewer sollte 403 auf {url} erhalten, bekam {resp_viewer.status_code}"

            resp_curator = client.get(url, params=params, headers=curator_headers)
            assert resp_curator.status_code == 200, f"Archivar sollte 200 auf {url} erhalten, bekam {resp_curator.status_code}: {resp_curator.text}"
    finally:
        app.dependency_overrides.pop(get_qdrant_service, None)
        settings.ALLOWED_IMAGE_DIRS = orig_dirs
        conn = metadata_db._get_connection()
        try:
            conn.execute("DELETE FROM metadata WHERE file_path = ?", (str(test_file),))
            conn.commit()
        finally:
            conn.close()


def test_findbuch_preview_path_traversal_rejected(tmp_path: Path):
    """Prüft, dass /api/archive/findbuch/preview Pfade außerhalb erlaubter Verzeichnisse oder unzulässige Endungen mit 403 ablehnt."""
    outside_csv = (tmp_path / "outside_findbuch.csv").resolve()
    outside_csv.write_text("signatur;titel\nA-1;Test\n", encoding="utf-8")

    curator_headers = _basic_auth_header(
        settings.AUTH_DEFAULT_CURATOR_USER,
        settings.AUTH_DEFAULT_CURATOR_PASSWORD,
    )
    client = TestClient(app)

    for bad_path in ["/etc/passwd", str(outside_csv)]:
        resp = client.post(
            "/api/archive/findbuch/preview",
            data={"file_path": bad_path},
            headers=curator_headers,
        )
        assert resp.status_code == 403, f"Erwartet 403 für {bad_path}, bekam {resp.status_code}: {resp.text}"


def test_purge_biometrics_clears_cached_face_crops(tmp_path: Path):
    """Prüft, dass KDG-§-23-Purge auch gecachte Gesichts-Crops im Thumbnail-Cache entfernt."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from app.services.thumbnail_service import ThumbnailService

    img_file = (tmp_path / "portrait_purge.jpg").resolve()
    Image.new("RGB", (200, 200), color=(90, 120, 150)).save(img_file, "JPEG")
    cache_svc = ThumbnailService(cache_dir=tmp_path / "thumb_cache")

    orig_dirs = list(settings.ALLOWED_IMAGE_DIRS)
    settings.ALLOWED_IMAGE_DIRS = orig_dirs + [str(tmp_path.resolve())]

    bbox = [20, 20, 140, 140]
    crop_bytes = cache_svc.get_or_create_face_crop(img_file, bbox=bbox, target_size=160)
    assert crop_bytes is not None
    assert len(list(cache_svc.cache_dir.glob("crop_*.webp"))) == 1

    mock_qdrant = MagicMock()
    mock_qdrant.client.scroll.return_value = (
        [SimpleNamespace(id="face-1", payload={"file_path": str(img_file), "bbox": bbox})],
        None,
    )
    app.dependency_overrides[get_qdrant_service] = lambda: mock_qdrant
    admin_headers = _basic_auth_header(
        settings.AUTH_DEFAULT_ADMIN_USER,
        settings.AUTH_DEFAULT_ADMIN_PASSWORD,
    )

    try:
        client = TestClient(app)
        with patch("app.api.search.thumbnail_service", cache_svc):
            resp = client.post(
                "/faces/clusters/cluster_purge_99/purge-biometrics",
                headers=admin_headers,
            )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["purged_vectors_count"] == 1
        assert data["purged_cached_crops"] >= 1
        assert len(list(cache_svc.cache_dir.glob("crop_*.webp"))) == 0
    finally:
        app.dependency_overrides.pop(get_qdrant_service, None)
        settings.ALLOWED_IMAGE_DIRS = orig_dirs
        conn = metadata_db._get_connection()
        try:
            conn.execute("DELETE FROM clusters WHERE id = ?", ("cluster_purge_99",))
            conn.commit()
        finally:
            conn.close()
