from __future__ import annotations

import uuid

from .conftest import register


def test_password_reset_full_flow(client):
    email = f"reset-{uuid.uuid4().hex[:8]}@example.com"
    register(client, email, "Reset Investor")

    request_response = client.post("/api/auth/forgot-password", json={"email": email})
    assert request_response.status_code == 200, request_response.text
    body = request_response.json()
    assert "reset_token" in body
    token = body["reset_token"]

    bad = client.post(
        "/api/auth/reset-password",
        json={"token": "not-a-valid-token-value", "new_password": "NewStrongPass123!"},
    )
    assert bad.status_code == 400

    wrong = client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "short"},
    )
    assert wrong.status_code == 422

    reset_response = client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "NewStrongPass123!"},
    )
    assert reset_response.status_code == 200, reset_response.text

    old_login = client.post(
        "/api/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login", json={"email": email, "password": "NewStrongPass123!"}
    )
    assert new_login.status_code == 200, new_login.text

    reuse = client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "AnotherStrongPass123!"},
    )
    assert reuse.status_code == 400


def test_forgot_password_does_not_reveal_unknown_email(client):
    response = client.post(
        "/api/auth/forgot-password",
        json={"email": f"missing-{uuid.uuid4().hex[:8]}@example.com"},
    )
    assert response.status_code == 200
    body = response.json()
    assert "reset_token" not in body
    assert "If an account exists" in body["message"]
