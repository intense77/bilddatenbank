"""
Regressionstests für Phase 2 der PSO-Freigabe-Roadmap:
- PBKDF2 600.000 Iterationen + transparenter Rehash beim Login
- Passwort-Policy (>= 12 Zeichen)
- Session-Invalidierung bei Passwortwechsel, Sperrung & Löschung
- Master-Schreibschutz (physische Rotation Opt-In, XMP Mirror-Default)
- Dateisystem-Sandbox (403 vor 404 Existenz-Orakel, dynamische Mounts aus)
- IIIF- & Header-Härtung (CORS-Allowlist, Trusted Proxy, Zielauflösungslimit)
- XSS-, CSV- & XML-Härtung (network_service, findbuch-csv, defusedxml, lightbox.js)
- HTTP-Security-Header & API-Exposition (/docs, /openapi.json, /todo.html)
- Vollständige Audit-Logs mit echtem Operator
- Air-Gap-Modus für OpenCLIP & InsightFace
"""

import hashlib
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_image_rotation_service, get_qdrant_service
from app.core.auth import (
    PBKDF2_ITERATIONS,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.core.config import settings
from app.core.security import get_allowed_base_dirs, validate_safe_image_path
from app.main import app
from app.services.iiif_service import IIIFService
from app.services.metadata_db import metadata_db
from app.services.metadata_service import metadata_service
from app.services.network_service import NetworkService


def _legacy_hash_100k(password: str) -> str:
    salt = os.urandom(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"pbkdf2:sha256:100000:{salt.hex()}:{derived.hex()}"


def test_pbkdf2_600k_and_transparent_rehash():
    """Prüft 600.000 Iterationen und transparenten Rehash eines 100k-Althashes beim Login."""
    pw = "SicheresTestPasswort!2026"
    modern_hash = hash_password(pw)
    assert modern_hash.startswith(f"pbkdf2:sha256:{PBKDF2_ITERATIONS}:")
    assert PBKDF2_ITERATIONS == 600_000
    assert password_needs_rehash(modern_hash) is False
    assert verify_password(pw, modern_hash) is True

    legacy = _legacy_hash_100k(pw)
    assert password_needs_rehash(legacy) is True

    uname = "phase2_rehash_user"
    metadata_db.delete_user(uname)
    metadata_db.create_user(username=uname, password_hash=legacy, role="viewer", display_name="Rehash User")
    try:
        client = TestClient(app)
        resp = client.post("/auth/login", json={"username": uname, "password": pw})
        assert resp.status_code == 200
        updated = metadata_db.get_user_by_username(uname)
        assert updated is not None
        assert updated["password_hash"].startswith("pbkdf2:sha256:600000:")
        assert verify_password(pw, updated["password_hash"]) is True
    finally:
        metadata_db.delete_user(uname)


def test_password_policy_min_12_chars(auth_headers):
    """Prüft, dass Passwörter unter 12 Zeichen bei Anlage und Änderung abgewiesen werden."""
    client = TestClient(app)
    headers = auth_headers["admin"]

    r_create = client.post(
        "/auth/users",
        json={"username": "short_pw_user", "password": "zu_kurz_12", "role": "viewer"},
        headers=headers,
    )
    assert r_create.status_code == 422

    uname = "phase2_policy_user"
    metadata_db.delete_user(uname)
    r_ok = client.post(
        "/auth/users",
        json={"username": uname, "password": "LangesPasswort123!", "role": "viewer"},
        headers=headers,
    )
    assert r_ok.status_code == 201
    try:
        r_patch_short = client.patch(
            f"/auth/users/{uname}",
            json={"password": "short"},
            headers=headers,
        )
        assert r_patch_short.status_code == 422
    finally:
        metadata_db.delete_user(uname)


def test_session_invalidation_on_password_change_disable_delete(auth_headers):
    """Prüft sofortige Session-Invalidierung bei Passwortwechsel, Sperrung und Löschung."""
    client = TestClient(app)
    admin_headers = auth_headers["admin"]
    uname = "phase2_session_user"
    pw1 = "ErstesPasswort!2026"
    pw2 = "ZweitesPasswort!2026"

    metadata_db.delete_user(uname)
    r_create = client.post(
        "/auth/users",
        json={"username": uname, "password": pw1, "role": "viewer"},
        headers=admin_headers,
    )
    assert r_create.status_code == 201

    try:
        # Login 1 -> gültiges Token
        tok1 = client.post("/auth/login", json={"username": uname, "password": pw1}).json()["token"]
        assert metadata_db.get_session(tok1) is not None

        # Passwortwechsel -> Session 1 muss invalidiert werden
        assert client.patch(f"/auth/users/{uname}", json={"password": pw2}, headers=admin_headers).status_code == 200
        assert metadata_db.get_session(tok1) is None

        # Login 2 -> Sperrung invalidiert Session 2
        tok2 = client.post("/auth/login", json={"username": uname, "password": pw2}).json()["token"]
        assert metadata_db.get_session(tok2) is not None
        assert client.patch(f"/auth/users/{uname}", json={"is_active": False}, headers=admin_headers).status_code == 200
        assert metadata_db.get_session(tok2) is None

        # Reaktivieren, Login 3 -> Löschen invalidiert Session 3
        assert client.patch(f"/auth/users/{uname}", json={"is_active": True}, headers=admin_headers).status_code == 200
        tok3 = client.post("/auth/login", json={"username": uname, "password": pw2}).json()["token"]
        assert metadata_db.get_session(tok3) is not None
        assert client.delete(f"/auth/users/{uname}", headers=admin_headers).status_code == 200
        assert metadata_db.get_session(tok3) is None
    finally:
        metadata_db.delete_user(uname)


def test_master_write_protection_rotation_and_xmp(auth_headers, tmp_path: Path):
    """Prüft Opt-In für physische Rotation sowie Mirror-Default für XMP-Sidecars."""
    client = TestClient(app)
    test_img = Path("data/test_phase2_master.jpg")
    test_img.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color="blue").save(test_img)

    mock_rot = MagicMock()
    mock_rot.rotate_image.return_value = {"success": True, "rotation_method": "virtual_non_destructive"}
    mock_qdrant = MagicMock()
    mock_qdrant.client.scroll.return_value = ([], None)
    app.dependency_overrides[get_image_rotation_service] = lambda: mock_rot
    app.dependency_overrides[get_qdrant_service] = lambda: mock_qdrant

    orig_ro = settings.ARCHIVE_READ_ONLY_MASTERS
    orig_allow_rot = settings.ALLOW_PHYSICAL_MASTER_ROTATION
    try:
        # Kurator darf virtual=False nicht nutzen
        r_cur = client.post(
            "/images/rotate",
            json={"path": str(test_img.resolve()), "angle": 90, "virtual": False},
            headers=auth_headers["curator"],
        )
        assert r_cur.status_code == 403

        # Admin ohne Opt-In darf virtual=False ebenfalls nicht nutzen
        settings.ARCHIVE_READ_ONLY_MASTERS = True
        settings.ALLOW_PHYSICAL_MASTER_ROTATION = False
        r_adm_blocked = client.post(
            "/images/rotate",
            json={"path": str(test_img.resolve()), "angle": 90, "virtual": False},
            headers=auth_headers["admin"],
        )
        assert r_adm_blocked.status_code == 403

        # Virtuelle Rotation funktioniert und wird protokolliert
        r_virt = client.post(
            "/images/rotate",
            json={"path": str(test_img.resolve()), "angle": 90, "virtual": True},
            headers=auth_headers["curator"],
        )
        assert r_virt.status_code == 200

        # XMP-Write mit force_mirror=False wird bei ARCHIVE_READ_ONLY_MASTERS=True blockiert
        r_xmp_blocked = client.post(
            "/images/xmp/write",
            params={"path": str(test_img.resolve()), "force_mirror": False},
            headers=auth_headers["curator"],
        )
        assert r_xmp_blocked.status_code == 403

        # Default force_mirror=True schreibt ins Mirror-Verzeichnis
        r_xmp_mirror = client.post(
            "/images/xmp/write",
            params={"path": str(test_img.resolve())},
            headers=auth_headers["curator"],
        )
        assert r_xmp_mirror.status_code == 200
        xmp_data = r_xmp_mirror.json()
        assert xmp_data["location"] == "mirror_directory"
        Path(xmp_data["target_path"]).unlink(missing_ok=True)
    finally:
        settings.ARCHIVE_READ_ONLY_MASTERS = orig_ro
        settings.ALLOW_PHYSICAL_MASTER_ROTATION = orig_allow_rot
        app.dependency_overrides.pop(get_image_rotation_service, None)
        app.dependency_overrides.pop(get_qdrant_service, None)
        test_img.unlink(missing_ok=True)


def test_filesystem_sandbox_no_existence_oracle_and_no_dynamic_mounts():
    """Nicht existierende Pfade außerhalb der Sandbox müssen 403 (nicht 404) liefern."""
    orig_dyn = settings.ALLOW_DYNAMIC_MOUNT_DIRS
    try:
        settings.ALLOW_DYNAMIC_MOUNT_DIRS = False
        allowed = [str(p) for p in get_allowed_base_dirs()]
        assert not any(p.startswith("/media") or p.startswith("/mnt") for p in allowed)

        with pytest.raises(HTTPException) as exc_info:
            validate_safe_image_path("/etc/definitely_not_existing_xyz_12345.jpg")
        assert exc_info.value.status_code == 403
    finally:
        settings.ALLOW_DYNAMIC_MOUNT_DIRS = orig_dyn


def test_iiif_cors_trusted_proxy_and_size_limit(tmp_path: Path):
    """Prüft IIIF-CORS-Allowlist, X-Forwarded-Host-Schutz und Zielauflösungslimits."""
    test_img = Path("data/test_phase2_iiif.jpg")
    test_img.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 300), color="green").save(test_img)

    iiif_svc = IIIFService(cache_dir=tmp_path / "iiif_cache")
    identifier = iiif_svc.encode_identifier(test_img)
    client = TestClient(app)

    orig_trusted = list(settings.TRUSTED_PROXY_HOSTS)
    orig_cors = list(settings.CORS_ORIGINS)
    try:
        settings.CORS_ORIGINS = ["http://localhost:8000"]

        # Fremde Origin erhält kein Access-Control-Allow-Origin: *
        r_evil = client.get(
            f"/api/iiif/{identifier}/info.json",
            headers={"Origin": "https://evil.example"},
        )
        assert r_evil.status_code == 200
        assert "access-control-allow-origin" not in {k.lower() for k in r_evil.headers.keys()}

        # Erlaubte Origin wird reflektiert
        r_ok = client.get(
            f"/api/iiif/{identifier}/info.json",
            headers={"Origin": "http://localhost:8000"},
        )
        assert r_ok.status_code == 200
        assert r_ok.headers.get("access-control-allow-origin") == "http://localhost:8000"

        # Untrusted Proxy Header wird ignoriert (TestClient host ist 'testclient')
        settings.TRUSTED_PROXY_HOSTS = ["127.0.0.1"]
        r_untrusted = client.get(
            f"/api/iiif/{identifier}/info.json",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "attacker.example"},
        )
        assert "attacker.example" not in r_untrusted.json()["id"]

        # Trusted Proxy Header wird akzeptiert
        settings.TRUSTED_PROXY_HOSTS = ["testclient"]
        r_trusted = client.get(
            f"/api/iiif/{identifier}/info.json",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "archiv.dioezese.de"},
        )
        assert r_trusted.json()["id"].startswith("https://archiv.dioezese.de/api/iiif/")

        # Übergroße Zielauflösung wird abgelehnt (400)
        with pytest.raises(HTTPException) as exc_info:
            iiif_svc.render_tile(identifier, "full", "10000,10000", "0", "default", "jpg")
        assert exc_info.value.status_code == 400
    finally:
        settings.TRUSTED_PROXY_HOSTS = orig_trusted
        settings.CORS_ORIGINS = orig_cors
        test_img.unlink(missing_ok=True)


def test_xss_csv_xml_hardening():
    """Prüft HTML-Escaping im Netzwerkgraph, CSV-Formel-Schutz, defusedxml und lightbox.js."""
    # 1. network_service html.escape
    mock_qdrant = MagicMock()
    ns = NetworkService(qdrant_service=mock_qdrant)
    xss_name = '<script>alert("xss")</script>'
    with patch.object(ns, "_get_cluster_faces", return_value=({"/a.jpg"}, xss_name, 1)), \
         patch.object(ns, "get_co_occurrences", return_value=[]):
        graph = ns.get_network_graph("cluster_1")
    title_html = graph["nodes"][0]["title"]
    assert "<script>" not in title_html
    assert "&lt;script&gt;" in title_html

    # 2. CSV-Formel-Escaping in POST /export/findbuch-csv
    client = TestClient(app)
    resp = client.post(
        "/export/findbuch-csv",
        json={
            "items": [
                {
                    "file_path": "/data/a.jpg",
                    "signature": "=cmd|' /C calc'!A0",
                    "title": "+SUM(1,2)",
                    "creator": "-1+1",
                    "notes": "@HYPERLINK(\"http://evil\")",
                }
            ]
        },
    )
    assert resp.status_code == 200
    text = resp.content.decode("utf-8-sig")
    assert "'=cmd|" in text
    assert "'+SUM(1,2)" in text
    assert "'-1+1" in text
    assert "'@HYPERLINK" in text

    # 3. defusedxml blockiert Entity-Expansion / DTD in extract_xmp
    malicious_xmp = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description>&lol2;</rdf:Description></rdf:RDF>'
    )
    fake_img = MagicMock()
    fake_img.info = {"xmp": malicious_xmp}
    assert metadata_service.extract_xmp(fake_img) == {}

    # 4. lightbox.js enthält keine inline onclick=/onchange= Handler mehr
    lightbox_js = Path("static/js/lightbox.js").read_text(encoding="utf-8")
    assert "onclick=" not in lightbox_js
    assert "onchange=" not in lightbox_js


def test_security_headers_and_api_exposition():
    """Prüft HTTP-Security-Header sowie Deaktivierung von /docs, /openapi.json und /todo.html."""
    client = TestClient(app)
    r = client.get("/api")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "SAMEORIGIN"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "default-src 'self'" in r.headers.get("content-security-policy", "")
    assert r.json()["docs_url"] is None

    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/todo.html").status_code == 404


def test_audit_log_events_recorded(auth_headers, test_users):
    """Prüft Audit-Log-Einträge für Auth-Events und System-Endpunkte mit echtem Operator."""
    client = TestClient(app)
    admin_user = test_users["admin"]

    # Login fehlgeschlagen
    client.post("/auth/login", json={"username": admin_user["username"], "password": "wrong-password-123"})
    # Login erfolgreich & Logout
    r_login = client.post("/auth/login", json={"username": admin_user["username"], "password": admin_user["password"]})
    assert r_login.status_code == 200
    tok = r_login.json()["token"]
    r_logout = client.post("/auth/logout", headers={"Authorization": f"Bearer {tok}"})
    assert r_logout.status_code == 200

    # Admin-Aktionen
    mock_qdrant = MagicMock()
    mock_qdrant.prune_orphaned_records.return_value = {"scanned": 0, "orphans_deleted": 0}
    app.dependency_overrides[get_qdrant_service] = lambda: mock_qdrant
    try:
        assert client.post("/api/system/prune?dry_run=true", headers=auth_headers["admin"]).status_code == 200
        assert client.post("/api/system/iiif-cache/prune?force=false", headers=auth_headers["admin"]).status_code == 200
    finally:
        app.dependency_overrides.pop(get_qdrant_service, None)

    logs = metadata_db.get_audit_logs(limit=50)
    actions = {entry["action"] for entry in logs}
    assert "LOGIN_FAILED" in actions
    assert "LOGIN_SUCCESS" in actions
    assert "LOGOUT" in actions
    assert "SYSTEM_PRUNE" in actions
    assert "PRUNE_IIIF_CACHE" in actions

    sys_prune = next(e for e in logs if e["action"] == "SYSTEM_PRUNE")
    assert sys_prune["operator"] == admin_user["username"]


def test_air_gap_mode_clip_and_face(monkeypatch, tmp_path: Path):
    """Prüft Air-Gap-Flags und Fail-Closed-Verhalten bei fehlenden lokalen Modellen."""
    from app.services.clip_service import ClipService
    from app.services.face_service import FaceService

    monkeypatch.setattr(settings, "AIR_GAP_MODE", True)
    monkeypatch.setattr(settings, "CLIP_LOCAL_WEIGHTS_PATH", str(tmp_path / "missing_weights.pt"))
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)

    with pytest.raises(FileNotFoundError):
        ClipService()

    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("TRANSFORMERS_OFFLINE") == "1"

    monkeypatch.setattr(settings, "INSIGHTFACE_MODEL_ROOT", str(tmp_path / "no_insightface"))
    with pytest.raises(RuntimeError, match="Air-Gap-Modus aktiv"):
        FaceService(model_name="buffalo_l")
