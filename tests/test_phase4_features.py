"""
Tests für Phase 4 (Alleinstellungsmerkmale):
- KDG-Schutzfristen-Ampel (Fristablauf-Assistent)
- Lesesaal-Wasserzeichen-Generator (virtuell ohne Master-Modifikation)
- DIN-EN-16095-Restaurierungs-Dossier (PDF)
- Historisches Fotoatelier-Lexikon & Amtszeiten-/Kirchenjahr-Plausibilitätsprüfung
"""

import base64
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import settings
from app.main import app
from app.services.archive_intelligence_service import analyze_image_intelligence
from app.services.image_transform_service import image_transform_service
from app.services.metadata_db import MetadataDatabase, metadata_db
from app.services.pdf_export_service import pdf_export_service


def _auth_header(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def test_kdg_protection_traffic_light(tmp_path: Path):
    """Prüft Klassifizierung in abgelaufen (grün), bald ablaufend (gelb) und aktiv (rot)."""
    db = MetadataDatabase(tmp_path / "ampel.db")
    today = date.today()
    past_embargo = (today - timedelta(days=5)).isoformat()
    soon_embargo = (today + timedelta(days=20)).isoformat()
    far_embargo = (today + timedelta(days=365)).isoformat()

    db.upsert_metadata(file_path="/a/expired.jpg", file_name="expired.jpg", title="Abgelaufen")
    db.set_item_protection("/a/expired.jpg", is_blocked=True, embargo_until=past_embargo)

    db.upsert_metadata(file_path="/a/soon.jpg", file_name="soon.jpg", title="Bald frei")
    db.set_item_protection("/a/soon.jpg", is_blocked=True, embargo_until=soon_embargo)

    db.upsert_metadata(file_path="/a/active.jpg", file_name="active.jpg", title="Gesperrt")
    db.set_item_protection("/a/active.jpg", is_blocked=True, embargo_until=far_embargo)

    res = db.get_expiring_protections(within_days=30)
    assert res["summary"]["expired_count"] == 1
    assert res["summary"]["expiring_soon_count"] == 1
    assert res["summary"]["active_count"] == 1
    assert res["expired"][0]["light"] == "green"
    assert res["expiring_soon"][0]["light"] == "yellow"
    assert res["active"][0]["light"] == "red"


def test_viewer_watermark_serving(tmp_path: Path):
    """Prüft virtuelles Wasserzeichen im Viewer-Modus ohne Änderung der Originaldatei."""
    img_path = (tmp_path / "wm_test.jpg").resolve()
    Image.new("RGB", (400, 300), color=(200, 200, 200)).save(img_path, "JPEG")
    orig_bytes = img_path.read_bytes()

    orig_dirs = list(settings.ALLOWED_IMAGE_DIRS)
    orig_wm = settings.VIEWER_WATERMARK_ENABLED
    settings.ALLOWED_IMAGE_DIRS = orig_dirs + [str(tmp_path)]
    settings.VIEWER_WATERMARK_ENABLED = True

    try:
        # Direkter Service-Test
        with Image.open(img_path) as raw:
            wm_img = image_transform_service.apply_viewer_watermark(raw, text="Diözesanarchiv Test")
            assert wm_img.size == (400, 300)

        # HTTP Serve-Test als anonymer Viewer
        client = TestClient(app)
        resp = client.get("/images/serve", params={"path": str(img_path), "max_dim": 300})
        assert resp.status_code == 200
        assert resp.headers.get("Cache-Control") == "private, max-age=3600"
        assert img_path.read_bytes() == orig_bytes
    finally:
        settings.ALLOWED_IMAGE_DIRS = orig_dirs
        settings.VIEWER_WATERMARK_ENABLED = orig_wm


def test_conservation_dossier_pdf_generation(tmp_path: Path):
    """Prüft die Erstellung eines DIN-EN-16095-Restaurierungs-Dossiers (PDF) inklusive Schadensboxen."""
    img_path = (tmp_path / "damage_doc.jpg").resolve()
    Image.new("RGB", (600, 400), color=(180, 170, 150)).save(img_path, "JPEG")

    orig_dirs = list(settings.ALLOWED_IMAGE_DIRS)
    settings.ALLOWED_IMAGE_DIRS = orig_dirs + [str(tmp_path)]
    try:
        pdf_bytes = pdf_export_service.generate_conservation_dossier_pdf([
            {
                "file_path": str(img_path),
                "file_name": "damage_doc.jpg",
                "signature": "KONS-1910-1",
                "title": "Glasplattennegativ St. Stephan",
                "date": "1910",
                "preservation_level": "III",
                "carrier_type": "glass_plate",
                "fixity_status": "OK",
                "sha256": "abc1234567890",
                "condition_notes": "Silberspiegelung am Rand dokumentiert.",
                "damages": [
                    {
                        "damage_type": "silver_mirroring",
                        "severity": "moderate",
                        "box_x": 10.0,
                        "box_y": 15.0,
                        "box_w": 30.0,
                        "box_h": 25.0,
                        "description": "Silberspiegelung oben links",
                    }
                ],
            }
        ])
        assert pdf_bytes.startswith(b"%PDF")
        assert len(pdf_bytes) > 1000
    finally:
        settings.ALLOWED_IMAGE_DIRS = orig_dirs


def test_studio_lexicon_and_plausibility_analysis(tmp_path: Path):
    """Prüft Fotoatelier-Stempelerkennung, Kirchenjahr-Erkennung und Amtszeiten-Plausibilität."""
    db = MetadataDatabase(tmp_path / "intel.db")
    db.upsert_photo_studio(
        name="Atelier Foto-Meyer",
        city="Augsburg",
        active_from=1898,
        active_to=1938,
        patterns=["Fotoatelier Meyer"],
    )
    db.upsert_person_biography(
        cluster_id="cluster_bischof_1",
        canonical_name="Bischof Joseph Freundorfer",
        birth_year=1894,
        death_year=1963,
        ordination_year=1920,
        consecration_year=1949,
    )
    img_path = "/archiv/bischof_primiz.jpg"
    db.upsert_metadata(
        file_path=img_path,
        file_name="bischof_primiz.jpg",
        title="Bischof Joseph Freundorfer bei Fronleichnam",
        date="1942",
        persons=["Bischof Joseph Freundorfer"],
    )
    db.save_ocr_text(img_path, "Stempel: Fotoatelier Meyer Augsburg")

    with patch("app.services.archive_intelligence_service.metadata_db", db):
        analysis = analyze_image_intelligence(img_path)

    assert len(analysis["studio_hints"]) == 1
    assert analysis["studio_hints"][0]["studio_name"] == "Atelier Foto-Meyer"
    assert any(ev["keyword"] == "fronleichnam" for ev in analysis["liturgical_events"])
    # 1942 > studio active_to (1938) AND 1942 < consecration_year (1949) mit Titel "Bischof"
    warn_types = {w["type"] for w in analysis["warnings"]}
    assert "studio_mismatch" in warn_types
    assert "office_before_consecration" in warn_types

    # API-Endpunkt-Zugriff als Kurator prüfen
    curator_headers = _auth_header(settings.AUTH_DEFAULT_CURATOR_USER, settings.AUTH_DEFAULT_CURATOR_PASSWORD)
    client = TestClient(app)
    r_studios = client.get("/api/archive/intelligence/studios", headers=curator_headers)
    assert r_studios.status_code == 200
    assert r_studios.json()["count"] >= 1
