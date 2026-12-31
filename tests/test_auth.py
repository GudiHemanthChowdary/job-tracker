"""Tests for sign-up, login and the token."""

from datetime import datetime, timedelta, timezone

import jwt

from app import config


def test_signup_returns_user_without_password(client):
    response = client.post(
        "/auth/signup", json={"email": "new@example.com", "password": "password123"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new@example.com"
    assert "password" not in body
    assert "password_hash" not in body


def test_password_is_hashed_not_stored_in_plain_text():
    from app.security import hash_password, verify_password

    stored = hash_password("password123")
    assert stored != "password123"
    assert stored.startswith("$2b$")  # bcrypt hash
    assert verify_password("password123", stored)
    assert not verify_password("wrong-password", stored)


def test_duplicate_email_is_rejected(client):
    payload = {"email": "dupe@example.com", "password": "password123"}
    assert client.post("/auth/signup", json=payload).status_code == 201
    response = client.post("/auth/signup", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"


def test_email_is_case_insensitive(client):
    client.post("/auth/signup", json={"email": "Mixed@Example.com", "password": "password123"})
    response = client.post(
        "/auth/login", json={"email": "mixed@example.com", "password": "password123"}
    )
    assert response.status_code == 200


def test_short_password_rejected(client):
    response = client.post("/auth/signup", json={"email": "x@example.com", "password": "short"})
    assert response.status_code == 422


def test_invalid_email_rejected(client):
    response = client.post(
        "/auth/signup", json={"email": "not-an-email", "password": "password123"}
    )
    assert response.status_code == 422


def test_login_with_wrong_password_fails(client, auth):
    response = client.post(
        "/auth/login", json={"email": "hemanth@example.com", "password": "wrong-password"}
    )
    assert response.status_code == 401


def test_login_with_unknown_email_fails(client):
    response = client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "password123"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_me_returns_the_logged_in_user(client, auth):
    response = client.get("/auth/me", headers=auth)
    assert response.status_code == 200
    assert response.json()["email"] == "hemanth@example.com"


def test_me_without_token_is_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_garbage_token_is_401(client):
    response = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


def test_expired_token_is_401(client, auth):
    # Build a real, correctly signed token that expired an hour ago.
    expired = jwt.encode(
        {
            "sub": "1",
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        },
        config.SECRET_KEY,
        algorithm=config.JWT_ALGORITHM,
    )
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


def test_token_signed_with_another_secret_is_401(client, auth):
    forged = jwt.encode(
        {"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        "some-other-secret",
        algorithm=config.JWT_ALGORITHM,
    )
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
