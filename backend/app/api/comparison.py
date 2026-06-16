"""Phase 5 — Candidate Comparison (Feature 1) + Explain Ranking (Feature 4).

Thin routes: verify ownership, load the requested evaluations, project them to
views, and delegate all analysis to ``comparison_service``.
"""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ResourceNotFoundError
from app.models.db_models import Evaluation, Job, User
from app.schemas.api import ComparisonRequest, ExplainRankingRequest
from app.services.candidate_view import build_view
from app.services.comparison_service import compare_candidates, explain_ranking

router = APIRouter(tags=["intelligence"])


def _owned_job(db: Session, job_id: uuid.UUID, user: User) -> Job:
    job = db.get(Job, job_id)
    if not job or job.owner_id != user.id:
        raise ResourceNotFoundError("Job not found.")
    return job


def _load_owned_evaluations(
    db: Session, ids: list[uuid.UUID], user: User, job_id: uuid.UUID | None = None
) -> list[Evaluation]:
    """Fetch evaluations by id, enforcing ownership (and optional job scope)."""
    found: list[Evaluation] = []
    for eid in ids:
        ev = db.get(Evaluation, eid)
        # 404 on any id that is missing, not owned, or outside the named job —
        # never partially compare across someone else's data.
        if not ev or ev.job.owner_id != user.id:
            raise ResourceNotFoundError("Evaluation not found.")
        if job_id is not None and ev.job_id != job_id:
            raise ResourceNotFoundError("Evaluation not found.")
        found.append(ev)
    return found


@router.post("/jobs/{job_id}/compare")
def compare(
    job_id: uuid.UUID,
    payload: ComparisonRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned_job(db, job_id, user)
    evals = _load_owned_evaluations(db, payload.evaluation_ids, user, job_id=job_id)
    views = [build_view(ev) for ev in evals]
    return compare_candidates(views)


@router.post("/jobs/{job_id}/explain-ranking")
def explain(
    job_id: uuid.UUID,
    payload: ExplainRankingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned_job(db, job_id, user)
    a, b = _load_owned_evaluations(
        db, [payload.evaluation_id_a, payload.evaluation_id_b], user, job_id=job_id
    )
    return explain_ranking(build_view(a), build_view(b))
