"""
Zentrale Pytest-Fixtures für Authentifizierung & RBAC.
Erzeugt isolierte Testbenutzer mit Laufzeit-Passwörtern, ohne produktive
Default-Passwörter in app.core.config vorauszusetzen, und räumt sie nach dem Testlauf auf.
"""

import base64
import secrets
import pytest

from app.core.auth import Role, hash_password
from app.services.metadata_db import metadata_db


def _basic_auth_header(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


@pytest.fixture(scope="session")
def test_users():
    """Legt temporäre RBAC-Testbenutzer in SQLite an und entfernt sie nach der Test-Session."""
    suffix = secrets.token_hex(4)
    specs = {
        "admin": (f"pytest_admin_{suffix}", secrets.token_urlsafe(16), Role.ADMIN.value, "Pytest Admin"),
        "curator": (f"pytest_curator_{suffix}", secrets.token_urlsafe(16), Role.CURATOR.value, "Pytest Kurator"),
        "viewer": (f"pytest_viewer_{suffix}", secrets.token_urlsafe(16), Role.VIEWER.value, "Pytest Lesesaal"),
    }
    created = {}
    for role_key, (username, password, role_val, display_name) in specs.items():
        metadata_db.create_user(
            username=username,
            password_hash=hash_password(password),
            role=role_val,
            display_name=display_name,
        )
        created[role_key] = {
            "username": username,
            "password": password,
            "role": role_val,
            "display_name": display_name,
            "headers": _basic_auth_header(username, password),
        }

    yield created

    for info in created.values():
        try:
            user = metadata_db.get_user_by_username(info["username"])
            if user:
                metadata_db.delete_user_sessions(user["id"])
            metadata_db.delete_user(info["username"])
        except Exception:
            pass


@pytest.fixture(scope="session")
def auth_headers(test_users):
    """Liefert Basic-Auth-Header-Dicts für 'admin', 'curator' und 'viewer'."""
    return {role: info["headers"] for role, info in test_users.items()}

