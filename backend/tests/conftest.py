"""Shared pytest fixtures for Lumora Exchange backend tests."""

from pathlib import Path
import sys

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from extensions import db  # noqa: E402
from seed import seed_admin, seed_platform_settings, seed_skills  # noqa: E402


@pytest.fixture
def app(tmp_path):
    application = create_app("testing")
    application.config["LOCAL_UPLOAD_DIR"] = str(tmp_path / "uploads")
    with application.app_context():
        db.create_all()
        seed_skills()
        seed_platform_settings()
        seed_admin()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def signup_and_client(app, name: str, email: str, password: str = "StrongPass1!"):
    c = app.test_client()
    resp = c.post(
        "/api/auth/signup",
        json={
            "name": name,
            "email": email,
            "password": password,
            "confirmPassword": password,
            "acceptedTerms": True,
        },
    )
    assert resp.status_code == 201, resp.get_json()
    return c, resp.get_json()["data"]["user"]
