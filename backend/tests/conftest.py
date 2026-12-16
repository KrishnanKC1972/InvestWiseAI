from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="investwise-tests-"))
os.environ["ENVIRONMENT"] = "test"
os.environ["MARKET_DATA_PROVIDER"] = "demo"
os.environ["NEWS_PROVIDER"] = "demo"
os.environ["FUNDAMENTALS_PROVIDER"] = "seed"
os.environ["DATABASE_PATH"] = str(TMP / "test.db")
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["SEED_DEMO"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-with-at-least-32-characters"
os.environ["LLM_PROVIDER"] = "none"
os.environ["LLM_PRIMARY_PROVIDER"] = "none"
os.environ["LLM_ENABLE_FALLBACK"] = "false"
os.environ["ALLOW_REPORT_DOWNLOAD"] = "false"
# The API test suite makes many requests from one TestClient address; keep the
# production limiter out of the way of functional tests.
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def demo_headers(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "demo@investwise.local", "password": "Demo@12345"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def register(client, email: str, name: str = "Test Investor"):
    response = client.post(
        "/api/auth/register",
        json={"email": email, "name": name, "password": "StrongPass123!"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, response.json()["user"]
