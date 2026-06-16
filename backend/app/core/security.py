"""Password hashing (bcrypt) and JWT access tokens (PyJWT).

Pure functions, no DB — fully unit-testable. Provider/algorithm/expiry come from
settings so they can be tuned without touching call sites.
"""
from __future__ import annotations

import datetime as dt

import bcrypt
import jwt

from app.core.config import get_settings

# bcrypt only hashes the first 72 bytes; truncate explicitly so longer inputs
# don't raise and behavior is well-defined.
_BCRYPT_MAX_BYTES = 72


def hash_password(password: str) -> str:
    digest = bcrypt.hashpw(password.encode("utf-8")[:_BCRYPT_MAX_BYTES], bcrypt.gensalt())
    return digest.decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:_BCRYPT_MAX_BYTES], hashed.encode("utf-8")
        )
    except (ValueError, TypeError):
        return False


def create_access_token(subject, expires_minutes: int | None = None) -> str:
    settings = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    minutes = (
        expires_minutes if expires_minutes is not None
        else settings.access_token_expire_minutes
    )
    payload = {
        "sub": str(subject),
        "iat": now,
        "exp": now + dt.timedelta(minutes=minutes),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode + verify a token. Raises jwt.PyJWTError on invalid/expired tokens."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
