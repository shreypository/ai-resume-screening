"""Authentication dependency: resolve the current user from a Bearer JWT."""
from __future__ import annotations

import uuid

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.metrics import METRICS
from app.core.security import decode_access_token
from app.models.db_models import User

# auto_error=False so we raise our own consistent 401 envelope (not FastAPI's 403).
_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Not authenticated.")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise AuthenticationError("Invalid or expired token.")

    sub = payload.get("sub")
    if not sub:
        raise AuthenticationError("Invalid token.")
    try:
        user_id = uuid.UUID(str(sub))
    except ValueError:
        raise AuthenticationError("Invalid token.")

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or inactive.")
    # Observability: count this user as active (TTL window, Phase 7 F3).
    METRICS.mark_active_user(user.id)
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Dependency for admin-only endpoints. 403 if the caller is not an admin.

    Layered on top of ``get_current_user`` so authentication (401) is enforced
    first, then authorization (403) — admin routes never leak to anonymous users.
    """
    if not getattr(user, "is_admin", False):
        raise AuthorizationError("Administrator access required.")
    return user
