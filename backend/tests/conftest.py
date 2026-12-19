import os
import sys
import tempfile
from pathlib import Path

# Set test environment BEFORE importing app modules
TMP_DIR = Path(tempfile.mkdtemp(prefix="campuscare_test_"))
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'test_campuscare.db').as_posix()}"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_UPLOAD_DIR"] = str(TMP_DIR / "uploads")
os.environ["SECRET_KEY"] = "test-secret-key-for-campuscare-at-least-32-chars-long"
os.environ["OPENAI_API_KEY"] = ""  # Test honest unconfigured fallback & deterministic logic
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.middleware.rate_limit import rate_limiter
from app.services.seed_service import create_super_admin, seed_reference_data


@pytest.fixture(scope="session", autouse=True)
def init_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_reference_data(db)
        create_super_admin(db, email="admin@campuscare.edu", password="AdminPassword123", full_name="Super Admin")
    finally:
        db.close()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def reset_rate_limits():
    rate_limiter.reset()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def meta(client):
    resp = client.get("/api/meta/bootstrap")
    assert resp.status_code == 200
    return resp.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_token(client):
    r = client.post("/api/auth/login", json={"email": "admin@campuscare.edu", "password": "AdminPassword123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]
