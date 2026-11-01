import shutil
from pathlib import Path
from PIL import Image, ImageOps
from app.services.image_rotation_service import ImageRotationService
from app.services.thumbnail_service import ThumbnailService


from app.core.config import settings


class MockIndexingService:
    def reindex_single_image(self, file_path):
        return True, 0


def test_worm_master_protection():
    """Prüft, dass physische Transformationen bei aktiver WORM-Richtlinie blockiert werden."""
    thumb_svc = ThumbnailService(cache_dir=Path("/tmp/test_thumb_cache"))
    indexing_svc = MockIndexingService()
    rot_svc = ImageRotationService(indexing_service=indexing_svc, thumbnail_service_instance=thumb_svc)

    test_file = Path("/tmp/test_worm_guard.jpg")
    try:
        img = Image.new("RGB", (100, 200), color=(100, 150, 200))
        img.save(test_file, quality=95)

        # Bei ARCHIVE_READ_ONLY_MASTERS=True muss physische Drehung blockiert werden
        settings.ARCHIVE_READ_ONLY_MASTERS = True
        try:
            rot_svc.rotate_image(test_file, angle=90, virtual=False)
            assert False, "PermissionError erwartet bei ARCHIVE_READ_ONLY_MASTERS=True"
        except PermissionError as err:
            assert "Archiv-Schreibschutz aktiv" in str(err)

        # Virtuelle Drehung muss immer erfolgreich sein
        res_virt = rot_svc.rotate_image(test_file, angle=90, virtual=True)
        assert res_virt["success"] is True
        assert res_virt["bitstream_preserved"] is True
        assert res_virt["rotation_method"] == "virtual_non_destructive"

        print("✓ WORM master protection test passed successfully!")
    finally:
        test_file.unlink(missing_ok=True)


def test_jpeg_rotation():
    thumb_svc = ThumbnailService(cache_dir=Path("/tmp/test_thumb_cache"))
    indexing_svc = MockIndexingService()
    rot_svc = ImageRotationService(indexing_service=indexing_svc, thumbnail_service_instance=thumb_svc)

    test_file = Path("/tmp/test_rot_unit.jpg")
    # Für physischen Algorithmustest Schreibschutz temporär deaktivieren
    orig_worm = settings.ARCHIVE_READ_ONLY_MASTERS
    settings.ARCHIVE_READ_ONLY_MASTERS = False
    try:
        # Create 100x200 portrait image
        img = Image.new("RGB", (100, 200), color=(120, 180, 240))
        img.save(test_file, quality=95)

        # 1. Rotate 90 deg clockwise
        res90 = rot_svc.rotate_image(test_file, angle=90, virtual=False)
        assert res90["success"] is True
        assert res90["width"] == 200
        assert res90["height"] == 100
        assert "lossless" in res90["rotation_method"]

        with Image.open(test_file) as r90:
            assert ImageOps.exif_transpose(r90).size == (200, 100)

        # 2. Rotate -90 deg (270 deg CW) -> back to 100x200
        res_back = rot_svc.rotate_image(test_file, angle=-90, virtual=False)
        assert res_back["success"] is True
        assert res_back["width"] == 100
        assert res_back["height"] == 200

        with Image.open(test_file) as r_back:
            assert ImageOps.exif_transpose(r_back).size == (100, 200)

        print("✓ JPEG lossless rotation test passed successfully!")

    finally:
        settings.ARCHIVE_READ_ONLY_MASTERS = orig_worm
        test_file.unlink(missing_ok=True)


def test_png_rotation():
    thumb_svc = ThumbnailService(cache_dir=Path("/tmp/test_thumb_cache"))
    indexing_svc = MockIndexingService()
    rot_svc = ImageRotationService(indexing_service=indexing_svc, thumbnail_service_instance=thumb_svc)

    test_file = Path("/tmp/test_rot_unit.png")
    orig_worm = settings.ARCHIVE_READ_ONLY_MASTERS
    settings.ARCHIVE_READ_ONLY_MASTERS = False
    try:
        img = Image.new("RGB", (150, 300), color=(200, 100, 50))
        img.save(test_file, format="PNG")

        res90 = rot_svc.rotate_image(test_file, angle=90, virtual=False)
        assert res90["success"] is True
        assert res90["width"] == 300
        assert res90["height"] == 150
        assert res90["rotation_method"] == "lossless_png"

        print("✓ PNG lossless rotation test passed successfully!")
    finally:
        settings.ARCHIVE_READ_ONLY_MASTERS = orig_worm
        test_file.unlink(missing_ok=True)


if __name__ == "__main__":
    test_worm_master_protection()
    test_jpeg_rotation()
    test_png_rotation()
    print("All rotation & WORM unit tests passed!")
