"""Flask application route protection, RBAC, and API contract tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app  # noqa: E402
from config import TestingConfig  # noqa: E402


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    """Create Flask test client with isolated auth lookup monkeypatching."""
    fake_users = {
        1: {
            "user_id": 1,
            "employee_id": "ADM-001",
            "full_name": "Chief Admin",
            "email": "admin@riverwatch.gov",
            "department": "HQ GIS",
            "role": "Administrator",
            "account_status": "Active",
            "created_at": "2026-12-28",
        },
        2: {
            "user_id": 2,
            "employee_id": "EMP-102",
            "full_name": "Field Officer",
            "email": "officer@riverwatch.gov",
            "department": "North Basin",
            "role": "Government Employee",
            "account_status": "Active",
            "created_at": "2026-12-28",
        },
        3: {
            "user_id": 3,
            "employee_id": "EMP-103",
            "full_name": "Suspended Officer",
            "email": "suspended@riverwatch.gov",
            "department": "South Basin",
            "role": "Government Employee",
            "account_status": "Deactivated",
            "created_at": "2026-12-28",
        },
    }

    monkeypatch.setattr("services.auth_service.get_user_by_id", lambda uid: fake_users.get(uid))
    application = create_app(TestingConfig)
    with application.test_client() as test_client:
        yield test_client


def test_public_and_protected_page_guards(client) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200
    assert client.get("/contact").status_code == 200

    # Protected pages redirect unauthenticated users to /login
    assert client.get("/analysis").status_code == 302
    assert client.get("/results").status_code == 302
    assert client.get("/admin").status_code == 302

    # Protected APIs return 401
    assert client.get("/api/analysis/history").status_code == 401
    assert client.get("/api/admin/users").status_code == 401


def test_self_registration_creates_standard_user_and_logs_in(client, monkeypatch: pytest.MonkeyPatch) -> None:
    created = {
        "user_id": 10,
        "employee_id": "USR-TEST01",
        "full_name": "Regular User",
        "email": "user@gmail.com",
        "department": "General Operations",
        "role": "Government Employee",
        "account_status": "Active",
        "created_at": "2026-12-29",
    }

    monkeypatch.setattr(
        "routes.auth_api.register_user",
        lambda **kwargs: (created, None, 201),
    )
    monkeypatch.setattr(
        "services.auth_service.get_user_by_id",
        lambda uid: created if uid == 10 else None,
    )

    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Regular User",
            "email": "user@gmail.com",
            "password": "StrongPass123",
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["user"]["email"] == "user@gmail.com"
    assert client.get("/analysis").status_code == 200
    assert client.get("/api/admin/users").status_code == 403


def test_rbac_blocks_employee_from_admin_and_blocks_deactivated_session(client) -> None:
    # Simulate Government Employee session
    with client.session_transaction() as sess:
        sess["user_id"] = 2

    assert client.get("/analysis").status_code == 200
    assert client.get("/admin").status_code == 302
    assert client.get("/api/admin/users").status_code == 403

    # Deactivated account session must be immediately cleared & rejected
    with client.session_transaction() as sess:
        sess["user_id"] = 3
    assert client.get("/api/analysis/history").status_code == 401
