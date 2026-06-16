"""Phase 7B — admin-only operational endpoints.

All routes require the ``require_admin`` dependency (401 if anonymous, 403 if a
non-admin). They surface the Phase 7A infrastructure to the admin UI:

  * ``GET /admin/metrics``     — platform totals + activity/performance/cache.
  * ``GET /admin/audit-logs``  — paginated, action-filterable audit trail.
  * ``GET /admin/health``      — readiness summary (same checks as ``/ready``).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import require_admin
from app.core.database import get_db
from app.core.health import readiness
from app.core.metrics import (
    CACHE_HITS, CACHE_MISSES, CHAT_REQUESTS, EVALUATION_SECONDS,
    EVALUATIONS_PROCESSED, METRICS, SEARCH_REQUESTS, UPLOADS,
)
from app.core.queue import get_task_queue
from app.models.db_models import (
    AuditLog, Candidate, Evaluation, Job, User,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def _count(db: Session, model) -> int:
    try:
        return db.query(model).count()
    except Exception:
        return 0


@router.get("/metrics")
def admin_metrics(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Aggregate platform metrics: DB totals + in-process observability."""
    snap = METRICS.snapshot()
    counters = snap["counters"]
    timers = snap["timers"]
    eval_timer = timers.get(EVALUATION_SECONDS, {})

    hits = counters.get(CACHE_HITS, 0)
    misses = counters.get(CACHE_MISSES, 0)
    total_cache = hits + misses
    hit_rate = round(hits / total_cache, 4) if total_cache else None

    return {
        "totals": {
            "users": _count(db, User),
            "jobs": _count(db, Job),
            "candidates": _count(db, Candidate),
            "evaluations": _count(db, Evaluation),
        },
        "activity": {
            "uploads": counters.get(UPLOADS, 0),
            "evaluations_processed": counters.get(EVALUATIONS_PROCESSED, 0),
            "search_requests": counters.get(SEARCH_REQUESTS, 0),
            "chat_requests": counters.get(CHAT_REQUESTS, 0),
        },
        "performance": {
            "avg_processing_seconds": eval_timer.get("avg_seconds", 0.0),
            "last_processing_seconds": eval_timer.get("last_seconds", 0.0),
            "evaluations_timed": eval_timer.get("count", 0),
        },
        "cache": {"hits": hits, "misses": misses, "hit_rate": hit_rate},
        "queue": {"depth": _safe_queue_depth()},
        "active_users": snap["gauges"].get("active_users", 0),
    }


def _safe_queue_depth() -> int:
    try:
        return get_task_queue().pending()
    except Exception:
        return 0


@router.get("/audit-logs")
def admin_audit_logs(
    action: str | None = Query(None, description="filter by action code"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Paginated audit trail, newest first, optionally filtered by action."""
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    total = q.count()
    rows = (
        q.order_by(AuditLog.timestamp.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "logs": [
            {
                "id": str(r.id),
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "user_email": r.user_email,
                "action": r.action,
                "resource": r.resource,
                "resource_id": r.resource_id,
                "metadata": r.meta,
                "ip": r.ip,
            }
            for r in rows
        ],
    }


@router.get("/health")
def admin_health(_: User = Depends(require_admin)):
    """Readiness summary for the admin system-health view."""
    return readiness()
