import os
import sys
import tempfile
import uuid
from pathlib import Path

# --- Test environment -------------------------------------------------------------------
# Must be set before `app` is imported: settings are read once at import time. Values are
# forced (not setdefault) so a developer's own .env or shell can never leak into tests.
_TEST_UPLOADS = tempfile.mkdtemp(prefix="ankur_test_uploads_")

# By default the suite runs on a private in-memory SQLite database. To run it against a real
# server (CI does this for Postgres), set TEST_DATABASE_URL. Every table in that database is
# DROPPED before and after the run, so its name must contain "test".
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if TEST_DATABASE_URL:
    from sqlalchemy.engine import make_url
    if "test" not in (make_url(TEST_DATABASE_URL).database or "").lower():
        raise RuntimeError(
            "TEST_DATABASE_URL must point at a database whose name contains 'test': the suite drops all its tables."
        )

os.environ.update({
    "ENVIRONMENT": "development",
    "DATABASE_URL": TEST_DATABASE_URL or "sqlite://",  # default: one shared in-memory database
    "SECRET_KEY": "test-only-signing-key-0123456789-abcdefghijklmnopqrstuvwxyz",
    "ADMIN_EMAIL": "admin@test.ankur",
    "ADMIN_PASSWORD": "TestAdminPass!42",
    "PASSWORD_HASH_ITERATIONS": "1000",  # fast hashing for tests only
    "RATE_LIMIT_ENABLED": "false",
    "UPLOAD_DIR": _TEST_UPLOADS,
})

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.config import settings  # noqa: E402
from app import ratelimit  # noqa: E402

API = "/api/v1"
ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="session")
def client():
    from app.database import Base, engine
    if TEST_DATABASE_URL:
        Base.metadata.drop_all(bind=engine)  # start from an empty schema on a persistent server
    # Entering the context runs the app lifespan: schema creation + admin/model seeding.
    with TestClient(app) as test_client:
        yield test_client
    if TEST_DATABASE_URL:
        engine.dispose()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    for limiter in ratelimit.ALL_LIMITERS:
        limiter.reset()
    yield


@pytest.fixture
def upload_dir() -> Path:
    return Path(settings.UPLOAD_DIR)


@pytest.fixture
def make_user(client):
    """Factory: register a fresh farmer and return (headers, user_json)."""
    def _make(name: str = "Test Farmer", password: str = "Farmer!Pass123"):
        email = f"farmer_{uuid.uuid4().hex[:10]}@example.com"
        r = client.post(f"{API}/auth/register", json={
            "email": email, "password": password, "name": name,
            "districtId": "bogura", "areaUnit": "acre",
        })
        assert r.status_code == 201, r.text
        body = r.json()
        return {"Authorization": f"Bearer {body['accessToken']}"}, body["user"]
    return _make


@pytest.fixture
def admin_headers(client):
    r = client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "admin"
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


@pytest.fixture
def make_farm(client):
    def _make(headers, name: str = "North Aman Plot", district: str = "bogura", crop: str = "rice"):
        r = client.post(f"{API}/farms", headers=headers, json={
            "name": name, "crop": crop, "districtId": district,
            "areaAcres": 2.0, "plantingDate": "2026-07-15",
        })
        assert r.status_code == 201, r.text
        return r.json()
    return _make
