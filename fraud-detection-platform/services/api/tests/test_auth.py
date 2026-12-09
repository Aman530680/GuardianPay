import pytest
from tests.conftest import get_token


def test_login_success(client, seed_data):
    resp = client.post("/auth/login", json={"email": "admin@test.io", "password": "Password123!"})
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


def test_login_wrong_password(client, seed_data):
    resp = client.post("/auth/login", json={"email": "admin@test.io", "password": "wrong"})
    assert resp.status_code == 401


def test_login_unknown_email(client, seed_data):
    resp = client.post("/auth/login", json={"email": "nobody@test.io", "password": "Password123!"})
    assert resp.status_code == 401


def test_refresh_token(client, seed_data):
    login = client.post("/auth/login", json={"email": "admin@test.io", "password": "Password123!"})
    refresh_token = login.json()["refresh_token"]

    resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 200
    assert "access_token" in resp.json()


def test_refresh_token_reuse_rejected(client, seed_data):
    """Refresh token rotation: reusing old token must fail."""
    login = client.post("/auth/login", json={"email": "admin@test.io", "password": "Password123!"})
    refresh_token = login.json()["refresh_token"]

    # First use — OK
    client.post("/auth/refresh", json={"refresh_token": refresh_token})

    # Second use — must be rejected
    resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 401


def test_protected_endpoint_without_token(client, seed_data):
    resp = client.get("/v1/transactions")
    assert resp.status_code == 403  # HTTPBearer returns 403 when no credentials


def test_protected_endpoint_with_token(client, seed_data):
    token = get_token(client, "admin")
    resp = client.get("/v1/transactions", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
