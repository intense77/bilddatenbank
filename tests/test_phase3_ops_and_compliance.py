"""
Phase-3-Tests: Supply-Chain, SBOM, Deployment-Vorlagen, Lizenz-Inventar,
Versions-Vereinheitlichung und konfigurierbare IIIF-rights-URI.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app.core.config import settings
from app.services.iiif_service import IIIFService

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_version_unified_to_2_0_0():
    assert settings.VERSION == "2.0.0"
    freigabe = (ROOT_DIR / "freigabe_it_datenschutz.md").read_text(encoding="utf-8")
    assert "Version:** 2.0.0" in freigabe


def test_iiif_rights_uri_configurable(tmp_path):
    img_path = tmp_path / "sample.jpg"
    Image.new("RGB", (64, 64), color="blue").save(img_path)

    svc = IIIFService(cache_dir=tmp_path / "iiif_cache")
    ident = svc.encode_identifier(str(img_path))

    with patch.object(settings, "ALLOWED_IMAGE_DIRS", [str(tmp_path)]):
        # Standard-URI (RightsStatements.org CNE/1.0)
        info_default = svc.get_image_info(ident, base_url="http://testserver")
        assert info_default["rights"] == "https://rightsstatements.org/vocab/CNE/1.0/"

        manifest_default = svc.get_manifest(ident, base_url="http://testserver")
        assert manifest_default["rights"] == "https://rightsstatements.org/vocab/CNE/1.0/"

        # Benutzerdefinierter Override
        custom_uri = "https://creativecommons.org/publicdomain/mark/1.0/"
        with patch.object(settings, "IIIF_RIGHTS_URI", custom_uri):
            info_custom = svc.get_image_info(ident, base_url="http://testserver")
            assert info_custom["rights"] == custom_uri

            manifest_custom = svc.get_manifest(ident, base_url="http://testserver")
            assert manifest_custom["rights"] == custom_uri


def test_supply_chain_artifacts_present_and_valid():
    req = (ROOT_DIR / "requirements.txt").read_text(encoding="utf-8")
    for pkg in ("scipy==", "piexif==", "opencv-python==", "scikit-image==", "ImageHash==", "defusedxml==", "Markdown==", "pytest==", "httpx==", "timm==", "huggingface_hub=="):
        assert pkg in req, f"{pkg} fehlt gepinnt in requirements.txt"

    lock = (ROOT_DIR / "requirements.lock").read_text(encoding="utf-8")
    assert "fastapi==" in lock
    assert "qdrant-client==" in lock

    sbom_path = ROOT_DIR / "sbom" / "cyclonedx-sbom.json"
    assert sbom_path.exists()
    sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
    assert sbom["bomFormat"] == "CycloneDX"
    assert sbom["specVersion"] == "1.5"
    names = {c["name"] for c in sbom["components"]}
    assert "qdrant/qdrant" in names
    assert "tesseract" in names
    assert "vis-network" in names
    assert "defusedxml" in names


def test_deploy_templates_hardened():
    service = (ROOT_DIR / "deploy" / "bildersuche.service").read_text(encoding="utf-8")
    assert "User=bildersuche" in service
    assert "Group=bildersuche" in service
    exec_lines = [line for line in service.splitlines() if line.strip().startswith("ExecStart=")]
    assert len(exec_lines) == 1
    assert "--reload" not in exec_lines[0]
    assert "NoNewPrivileges=true" in service
    assert "ProtectSystem=strict" in service

    nginx = (ROOT_DIR / "deploy" / "nginx-bildersuche.conf").read_text(encoding="utf-8")
    assert "listen 443 ssl" in nginx
    assert "X-Forwarded-Proto https" in nginx
    assert "Strict-Transport-Security" in nginx

    caddy = (ROOT_DIR / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy 127.0.0.1:8000" in caddy
    assert "X-Forwarded-Proto https" in caddy


def test_licenses_and_docs_aligned():
    lic = (ROOT_DIR / "lizenzen.md").read_text(encoding="utf-8")
    for expected in (
        "Tesseract OCR",
        "vis-network",
        "SciPy",
        "OpenCV",
        "piexif",
        "ImageHash",
        "scikit-image",
        "timm",
        "huggingface_hub",
        "jpegtran",
        "defusedxml",
        "ENABLE_FACE_RECOGNITION=false",
    ):
        assert expected in lic, f"{expected} fehlt in lizenzen.md"

    freigabe = (ROOT_DIR / "freigabe_it_datenschutz.md").read_text(encoding="utf-8")
    assert "`session_id`" in freigabe
    assert "archive_session" not in freigabe
    assert "AUTH_COOKIE_SECURE=true" in freigabe
    assert "defusedxml" in freigabe
    assert "IIIF_RIGHTS_URI" in freigabe

    datenschutz = (ROOT_DIR / "datenschutz.md").read_text(encoding="utf-8")
    assert "`session_id`" in datenschutz
    assert "AUTH_COOKIE_SECURE=true" in datenschutz
    assert "defusedxml" in datenschutz
