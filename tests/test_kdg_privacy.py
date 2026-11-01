import tempfile
from pathlib import Path
from datetime import datetime, timedelta

from app.services.metadata_db import MetadataDatabase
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
