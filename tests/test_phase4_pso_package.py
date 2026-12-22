"""
Phase-4-Tests: Vollständigkeit des PSO-Einreichungspakets, Code-Dokumentations-Abgleich
und CLI-Notfall-Passwort-Reset (--reset-password).
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core import auth
from app.services.metadata_db import MetadataDatabase

ROOT_DIR = Path(__file__).resolve().parent.parent
PSO_DIR = ROOT_DIR / "docs" / "pso"


def test_pso_documents_present_and_complete():
    expected_docs = {
        "vvt_kdg31.md": [
            "§ 31 KDG",
            "Art. 30 DSGVO",
            "VVT-01",
            "VVT-02",
            "VVT-03",
            "VVT-04",
            "VVT-05",
            "VVT-06",
            "ENABLE_FACE_RECOGNITION=false",
            "QDRANT_API_KEY",
            "audit_log",
        ],
        "dsfa_kdg35.md": [
            "§ 35 KDG",
            "Art. 35 DSGVO",
            "Schwellwertanalyse",
            "Betriebsmodus A",
            "Betriebsmodus B",
            "§ 29 Abs. 1 KDG",
            "purge-biometrics",
            "Restrisiko",
        ],
        "loesch_aufbewahrungskonzept.md": [
            "AUTH_SESSION_EXPIRE_HOURS=24",
            "cleanup_expired_sessions",
            "delete_user_sessions",
            "audit_log",
            "DEACCESSION",
            "MAX_THUMBNAIL_CACHE_MB",
            "MAX_IIIF_CACHE_MB",
            "keep_days=7, keep_weeks=4",
            "purge-biometrics",
        ],
        "betriebs_incident_runbook.md": [
            "SOP-1",
            "SOP-2",
            "SOP-3",
            "SOP-4",
            "SOP-5",
            "--reset-password",
            "security_scan.sh",
            "PRAGMA integrity_check",
            "§ 33 KDG",
            "ADMIN_CLI_PASSWORD_RESET",
        ],
        "pruefbericht_sicherheit_rbac.md": [
            "cyclonedx-sbom.json",
            "SECURITY_SCAN.md",
            "requirements.lock",
            "pip check",
            "security_scan.sh",
            "test_rbac_and_auth.py",
            "test_phase4_pso_package.py",
        ],
    }

    for filename, required_terms in expected_docs.items():
        path = PSO_DIR / filename
        assert path.exists(), f"PSO-Dokument fehlt: {path}"
        content = path.read_text(encoding="utf-8")
        for term in required_terms:
            assert term in content, f"Pflichtinhalt '{term}' fehlt in {filename}"


def test_release_and_privacy_docs_match_code():
    freigabe = (ROOT_DIR / "freigabe_it_datenschutz.md").read_text(encoding="utf-8")
    assert "`audit_log`" in freigabe
    assert "audit_logs" not in freigabe
    assert "audit_deaccession_log" not in freigabe
    assert "400 MP" in freigabe
    assert "500 MP" not in freigabe
    assert "vis-network" in freigabe
    assert "TLS REVERSE-PROXY" in freigabe
    for ref in (
        "docs/pso/vvt_kdg31.md",
        "docs/pso/dsfa_kdg35.md",
        "docs/pso/loesch_aufbewahrungskonzept.md",
        "docs/pso/betriebs_incident_runbook.md",
        "docs/pso/pruefbericht_sicherheit_rbac.md",
    ):
        assert ref in freigabe, f"Verweis auf {ref} fehlt in freigabe_it_datenschutz.md"

    datenschutz = (ROOT_DIR / "datenschutz.md").read_text(encoding="utf-8")
    assert "AUTH_SESSION_EXPIRE_HOURS=24" in datenschutz
    assert "AUTH_LOGIN_MAX_ATTEMPTS=5" in datenschutz
    assert "AUTH_LOGIN_LOCKOUT_SECONDS=60" in datenschutz
    assert "ALLOW_PHYSICAL_MASTER_ROTATION=false" in datenschutz
    assert "/api/system/audit-log/export" in datenschutz
    for ref in (
        "docs/pso/vvt_kdg31.md",
        "docs/pso/dsfa_kdg35.md",
        "docs/pso/loesch_aufbewahrungskonzept.md",
        "docs/pso/betriebs_incident_runbook.md",
        "docs/pso/pruefbericht_sicherheit_rbac.md",
    ):
        assert ref in datenschutz, f"Verweis auf {ref} fehlt in datenschutz.md"


def test_cli_reset_password_updates_hash_invalidates_sessions_and_logs_audit(tmp_path):
    test_db = MetadataDatabase(db_path=str(tmp_path / "test_meta.db"))
    user_id = test_db.create_user(
        username="ops_admin",
        password_hash=auth.hash_password("OldStrongPassword!1"),
        role=auth.Role.ADMIN.value,
        display_name="Ops Admin",
    )
    test_db.create_session(
        token="tok-before-reset",
        user_id=user_id,
        expires_at=datetime.now() + timedelta(hours=24),
    )
    assert test_db.get_session("tok-before-reset") is not None

    with patch("app.services.metadata_db.metadata_db", test_db):
        # Zu kurzes Passwort wird abgelehnt
        with patch.object(
            sys,
            "argv",
            ["auth", "--reset-password", "--username", "ops_admin", "--password", "short"],
        ):
            with pytest.raises(SystemExit):
                auth._cli_main()

        # Session bleibt nach fehlgeschlagenem Reset erhalten
        assert test_db.get_session("tok-before-reset") is not None

        # Gültiger Reset aktualisiert Passwort, invalidiert Sessions und schreibt Audit-Log
        new_pw = "NewStrongPassword!2026"
        with patch.object(
            sys,
            "argv",
            ["auth", "--reset-password", "--username", "ops_admin", "--password", new_pw],
        ):
            auth._cli_main()

    updated = test_db.get_user_by_username("ops_admin")
    assert updated is not None
    assert auth.verify_password(new_pw, updated["password_hash"])
    assert not auth.verify_password("OldStrongPassword!1", updated["password_hash"])
    assert test_db.get_session("tok-before-reset") is None

    logs = test_db.get_audit_logs(limit=10)
    actions = [entry["action"] for entry in logs]
    assert "ADMIN_CLI_PASSWORD_RESET" in actions
