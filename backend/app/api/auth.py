"""Recruiter authentication: register + login."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.logging import get_logger
from app.core.security import create_access_token, hash_password, verify_password
from app.models.db_models import User
from app.schemas.auth import TokenOut, UserLogin, UserOut, UserRegister
from app.services import audit_service

router = APIRouter(prefix="/auth", tags=["auth"])
logger = get_logger("app.api.auth")


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(User.email == email).first()


def _is_admin_email(email: str) -> bool:
    """True if ``email`` is configured as an admin (ADMIN_EMAILS, case-insensitive)."""
    admins = {e.strip().lower() for e in get_settings().admin_emails if e.strip()}
    return (email or "").strip().lower() in admins


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=True,
        is_admin=_is_admin_email(payload.email),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Unique email violation — don't reveal more than necessary.
        db.rollback()
        logger.info("registration rejected: email already exists")
        raise ConflictError("Email already registered.")
    db.refresh(user)
    logger.info("registered user %s", user.id)
    return user


@router.post("/login", response_model=TokenOut)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    user = get_user_by_email(db, payload.email)
    # Verify password even when the user is missing is not necessary here; we use a
    # single generic error so the response doesn't disclose which part failed.
    if user is None or not verify_password(payload.password, user.hashed_password):
        logger.warning("failed login attempt for %s", payload.email)
        raise AuthenticationError("Invalid email or password.")
    if not user.is_active:
        raise AuthenticationError("Account is inactive.")

    # Keep the admin flag in sync with ADMIN_EMAILS so promotions take effect on
    # the next login without a manual DB edit.
    if _is_admin_email(user.email) and not user.is_admin:
        user.is_admin = True
        db.commit()

    settings = get_settings()
    token = create_access_token(user.id)
    logger.info("login ok for user %s", user.id)
    audit_service.record(
        db, action=audit_service.LOGIN, user=user, resource="auth", request=request,
    )
    return TokenOut(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        is_admin=bool(user.is_admin),
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    """Return the authenticated user (incl. admin flag) for SPA hydration."""
    return user


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Stateless JWT logout — the client discards the token; we record the event."""
    audit_service.record(
        db, action=audit_service.LOGOUT, user=user, resource="auth", request=request,
    )
    return None
