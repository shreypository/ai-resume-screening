"""Phase 5 — Recruiter Analytics (Feature 5) + Job Insights (Feature 6)."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.cache import cache_key, get_cache_provider
from app.core.database import get_db
from app.core.exceptions import ResourceNotFoundError
from app.models.db_models import Evaluation, Job, User
from app.services.analytics_service import compute_analytics, compute_insights
from app.services.candidate_view import build_view

router = APIRouter(tags=["intelligence"])


def _owned_job(db: Session, job_id: uuid.UUID, user: User) -> Job:
    job = db.get(Job, job_id)
    if not job or job.owner_id != user.id:
        raise ResourceNotFoundError("Job not found.")
    return job


def _job_views(db: Session, job_id: uuid.UUID) -> list[dict]:
    rows = db.query(Evaluation).filter(Evaluation.job_id == job_id).all()
    return [build_view(ev) for ev in rows]


@router.get("/jobs/{job_id}/analytics")
def analytics(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned_job(db, job_id, user)
    views = _job_views(db, job_id)
    cache = get_cache_provider()
    key = cache_key(job_id, "analytics", len(views))
    result = cache.get(key)
    if result is None:
        result = compute_analytics(views)
        cache.set(key, result)
    return result


@router.get("/jobs/{job_id}/insights")
def insights(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = _owned_job(db, job_id, user)
    return compute_insights(_job_views(db, job_id), job.required_skills or [])
