"""Phase 7, Feature 4 — Audit logging.

A thin helper that records security/business-relevant actions into the
``audit_logs`` table. Two design rules:

  * **Best-effort, never fatal.** Auditing must not break the request it
    describes: any failure is logged and swallowed (the action already happened).
  * **Self-contained commit.** ``record`` commits the log on the caller's
    session. It is always called *after* the action's own work is committed (or
    on read-only endpoints), so flushing the audit row never leaks partial state.

Action names are stable constants so the admin viewer can filter reliably.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.logging import get_logger
from app.models.db_models import AuditLog

logger = get_logger("app.services.audit")

# Stable action codes.
LOGIN = "login"
LOGOUT = "logout"
JOB_CREATED = "job.created"
RESUME_UPLOADED = "resume.uploaded"
CANDIDATE_EVALUATED = "candidate.evaluated"
SEMANTIC_SEARCH = "search.semantic"
RECRUITER_CHAT = "chat.recruiter"


def _client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    # Honour a single proxy hop if present, else the socket peer.
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    client = getattr(request, "client", None)
    return client.host[:64] if client and client.host else None


def record(
    db: Session,
    *,
    action: str,
    user: Any | None = None,
    resource: str = "",
    resource_id: Any | None = None,
    metadata: dict | None = None,
    request: Request | None = None,
) -> None:
    """Write an audit record. Best-effort — never raises into the caller."""
    try:
        log = AuditLog(
            user_id=getattr(user, "id", None),
            user_email=getattr(user, "email", "") or "",
            action=action,
            resource=resource,
            resource_id=str(resource_id) if resource_id is not None else None,
            meta=metadata,
            ip=_client_ip(request),
        )
        db.add(log)
        db.commit()
    except Exception:
        logger.exception("audit: failed to record action '%s'", action)
        try:
            db.rollback()
        except Exception:
            pass
