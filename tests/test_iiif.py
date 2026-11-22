import io
import shutil
from pathlib import Path
from PIL import Image
try:
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
except ImportError:
    TestClient = None
    app = None
    client = None

from app.services.iiif_service import IIIFService


def test_iiif_service_and_endpoints(tmp_path: Path):
    test_cache_dir = tmp_path / "iiif_cache"
    iiif_svc = IIIFService(cache_dir=test_cache_dir)

    # 1. Testbild anlegen (1200 x 800) in einem erlaubten Testverzeichnis
    test_img_path = Path("data/test_iiif_sample.jpg")
    test_img_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1200, 800), color=(180, 140, 100))
    img.save(test_img_path, format="JPEG")

    try:
        # 2. Identifier kodieren und auflösen
        identifier = iiif_svc.encode_identifier(test_img_path)
        resolved = iiif_svc.resolve_identifier(identifier)
        assert resolved.resolve() == test_img_path.resolve()

        # 3. info.json testen
        info = iiif_svc.get_image_info(identifier, base_url="http://testserver")
        assert info["width"] == 1200
        assert info["height"] == 800
        assert info["type"] == "ImageService3"
        assert len(info["tiles"]) > 0
        assert info["tiles"][0]["width"] == 512
        assert 1 in info["tiles"][0]["scaleFactors"]
        assert len(info["sizes"]) > 0

        # 4. Kacheln rendern (verschiedene Regionen, Größen, Formate)
        # a) Full, Max, WebP
        tile_bytes, mtype = iiif_svc.render_tile(
            identifier=identifier,
            region="full",
            size="max",
            rotation="0",
            quality="default",
            fmt="webp",
        )
        assert mtype == "image/webp"
        with Image.open(io.BytesIO(tile_bytes)) as r_img:
            assert r_img.size == (1200, 800)

        # b) Bounding Box Kachel 0,0,512,512 skaliert auf 256,256
        tile_bytes_crop, _ = iiif_svc.render_tile(
            identifier=identifier,
            region="0,0,512,512",
            size="256,256",
            rotation="0",
            quality="default",
            fmt="jpg",
        )
        with Image.open(io.BytesIO(tile_bytes_crop)) as r_crop:
            assert r_crop.size == (256, 256)

        # c) Square Region & Rotation 90 & Gray
        tile_rot, _ = iiif_svc.render_tile(
            identifier=identifier,
            region="square",
            size="200,200",
            rotation="90",
            quality="gray",
            fmt="png",
        )
        with Image.open(io.BytesIO(tile_rot)) as r_rot:
            assert r_rot.size == (200, 200)
            assert r_rot.mode == "L"

        # 5. IIIF Presentation API 3.0 Manifest testen
        manifest = iiif_svc.get_manifest(identifier, base_url="http://testserver")
        assert manifest["@context"] == "http://iiif.io/api/presentation/3/context.json"
        assert manifest["type"] == "Manifest"
        assert len(manifest["items"]) == 1
        assert manifest["items"][0]["type"] == "Canvas"
        assert manifest["items"][0]["width"] == 1200
        assert manifest["items"][0]["height"] == 800
        assert manifest["items"][0]["items"][0]["type"] == "AnnotationPage"

        # 6. HTTP Endpoints testen via TestClient
        if client is not None:
            resp_info = client.get(f"/api/iiif/{identifier}/info.json")
            assert resp_info.status_code == 200
            data = resp_info.json()
            assert data["width"] == 1200
            assert data["height"] == 800

            # Manifest HTTP endpoint
            resp_manifest = client.get(f"/api/iiif/{identifier}/manifest.json")
            assert resp_manifest.status_code == 200
            m_data = resp_manifest.json()
            assert m_data["type"] == "Manifest"
            assert len(m_data["items"]) == 1

            # Tile endpoint
            resp_tile = client.get(f"/api/iiif/{identifier}/0,0,512,512/512,/0/default.webp")
            assert resp_tile.status_code == 200
            assert resp_tile.headers["content-type"] == "image/webp"
            assert len(resp_tile.content) > 0

            # Redirect endpoint
            resp_red = client.get(f"/api/iiif/{identifier}", follow_redirects=False)
            assert resp_red.status_code == 303

    finally:
        test_img_path.unlink(missing_ok=True)


def test_iiif_recto_verso_manifest(tmp_path: Path):
    """Testet die automatische Erzeugung von 2 Canvases bei Recto/Verso-Zweiblattbeständen."""
    from app.services.metadata_db import metadata_db

    recto_path = Path("data/sample_doc_recto.jpg")
    verso_path = Path("data/sample_doc_verso.jpg")

    img_r = Image.new("RGB", (1000, 1500), color=(240, 230, 210))
    img_v = Image.new("RGB", (1000, 1500), color=(220, 210, 190))
    img_r.save(recto_path, format="JPEG")
    img_v.save(verso_path, format="JPEG")

    try:
        # In Metadata DB als Zweiblatt verknüpfen
        metadata_db.upsert_metadata(
            file_path=str(recto_path.resolve()),
            file_name="sample_doc_recto.jpg",
            title="Historische Urkunde (Vorderseite)",
            signature="URK-1742-01",
        )
        metadata_db.update_verso_notes(
            file_path=str(recto_path.resolve()),
            notes="Notiz auf Rückseite",
            companion_path=str(verso_path.resolve()),
            sheet_role="recto",
        )

        iiif_svc = IIIFService(cache_dir=tmp_path / "cache")
        recto_id = iiif_svc.encode_identifier(recto_path)

        manifest = iiif_svc.get_manifest(recto_id, base_url="http://archivar.local:8000")
        assert manifest["type"] == "Manifest"
        assert len(manifest["items"]) == 2, "Zweiblatt muss 2 Canvases erzeugen!"

        # Canvas 1: Recto
        c1 = manifest["items"][0]
        assert c1["label"]["de"] == ["Vorderseite (Recto)"]
        assert c1["width"] == 1000
        assert c1["height"] == 1500

        # Canvas 2: Verso
        c2 = manifest["items"][1]
        assert c2["label"]["de"] == ["Rückseite (Verso)"]
        assert c2["width"] == 1000
        assert c2["height"] == 1500

        # Metadaten-Prüfung
        labels = [m["label"]["de"][0] for m in manifest["metadata"]]
        assert "Archivsignatur" in labels
        assert "Titel / Bezeichnung" in labels

    finally:
        recto_path.unlink(missing_ok=True)
        verso_path.unlink(missing_ok=True)


def test_iiif_tile_cache_lru_pruning(tmp_path: Path):
    """Prüft Größenstatistik und LRU-Bereinigung des IIIF-Tile-Caches."""
    import os
    import time

    cache_dir = tmp_path / "iiif_cache"
    svc = IIIFService(cache_dir=cache_dir, max_cache_mb=1)

    sub_a = cache_dir / "aa"
    sub_b = cache_dir / "bb"
    sub_a.mkdir(parents=True, exist_ok=True)
    sub_b.mkdir(parents=True, exist_ok=True)

    old_tile = sub_a / "old_tile.jpg"
    new_tile = sub_b / "new_tile.jpg"
    old_tile.write_bytes(b"X" * (700 * 1024))
    new_tile.write_bytes(b"Y" * (700 * 1024))

    now = time.time()
    os.utime(old_tile, (now - 3600, now - 3600))
    os.utime(new_tile, (now, now))

    stats_before = svc.get_cache_stats()
    assert stats_before["total_files"] == 2
    assert stats_before["limit_exceeded"] is True

    res = svc.prune_lru()
    assert res["status"] == "pruned"
    assert res["pruned_count"] >= 1
    assert not old_tile.exists()
    assert new_tile.exists()
