"""Registration, login, and JWT primitives."""
import uuid

import jwt
import pytest

import app.api.auth as auth_module
from app.core.security import (
    create_access_token, decode_access_token, hash_password, verify_password,
)
from app.models.db_models import User


# ---- password hashing ----
def test_hash_and_verify_password():
    h = hash_password("s3cret-password")
    assert h != "s3cret-password"
    assert verify_password("s3cret-password", h) is True
    assert verify_password("wrong", h) is False


def test_verify_password_handles_bad_hash():
    assert verify_password("x", "not-a-bcrypt-hash") is False


# ---- JWT ----
def test_jwt_roundtrip():
    uid = uuid.uuid4()
    token = create_access_token(uid)
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["type"] == "access"


def test_jwt_expired_is_rejected():
    token = create_access_token(uuid.uuid4(), expires_minutes=-1)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_jwt_tampered_is_rejected():
    token = create_access_token(uuid.uuid4())
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token + "tamper")


# ---- /auth/register ----
def _reg(**over):
    body = {"email": "rec@example.com", "password": "password123", "full_name": "Rec"}
    body.update(over)
    return body


def test_register_success(client):
    r = client.post("/auth/register", json=_reg())
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "rec@example.com"
    assert "id" in body
    assert "hashed_password" not in body  # never expose the hash


def test_register_rejects_short_password(client):
    r = client.post("/auth/register", json=_reg(password="short"))
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


def test_register_rejects_bad_email(client):
    r = client.post("/auth/register", json=_reg(email="not-an-email"))
    assert r.status_code == 422


def test_register_duplicate_email_conflicts(client):
    assert client.post("/auth/register", json=_reg()).status_code == 201
    r = client.post("/auth/register", json=_reg())
    assert r.status_code == 409
    assert r.json()["error"] == "conflict"


# ---- /auth/login ----
def test_login_success(client, monkeypatch):
    user = User(email="rec@example.com", hashed_password=hash_password("password123"),
                full_name="Rec", is_active=True)
    user.id = uuid.uuid4()
    monkeypatch.setattr(auth_module, "get_user_by_email", lambda db, email: user)

    r = client.post("/auth/login", json={"email": "rec@example.com", "password": "password123"})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert decode_access_token(body["access_token"])["sub"] == str(user.id)


def test_login_wrong_password(client, monkeypatch):
    user = User(email="rec@example.com", hashed_password=hash_password("password123"),
                is_active=True)
    user.id = uuid.uuid4()
    monkeypatch.setattr(auth_module, "get_user_by_email", lambda db, email: user)

    r = client.post("/auth/login", json={"email": "rec@example.com", "password": "WRONG"})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_login_unknown_user(client, monkeypatch):
    monkeypatch.setattr(auth_module, "get_user_by_email", lambda db, email: None)
    r = client.post("/auth/login", json={"email": "nobody@example.com", "password": "password123"})
    assert r.status_code == 401


def test_login_inactive_account(client, monkeypatch):
    user = User(email="rec@example.com", hashed_password=hash_password("password123"),
                is_active=False)
    user.id = uuid.uuid4()
    monkeypatch.setattr(auth_module, "get_user_by_email", lambda db, email: user)

    r = client.post("/auth/login", json={"email": "rec@example.com", "password": "password123"})
    assert r.status_code == 401
