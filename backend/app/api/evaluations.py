"""Read endpoints powering the recruiter dashboard."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ResourceNotFoundError
from app.models.db_models import Evaluation, Job, User
from app.schemas.api import EvaluationDetail, EvaluationSummary, QuestionOut

router = APIRouter(tags=["evaluations"])


@router.get("/jobs/{job_id}/evaluations", response_model=list[EvaluationSummary])
def list_ranked(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Candidates ranked by score desc; pending/failed sink to the bottom."""
    # Only the job's owner may view its candidates.
    job = db.get(Job, job_id)
    if not job or job.owner_id != user.id:
        raise ResourceNotFoundError("Job not found.")

    rows = (
        db.query(Evaluation)
        .filter(Evaluation.job_id == job_id)
        .order_by(Evaluation.score.desc().nullslast(), Evaluation.created_at.asc())
        .all()
    )
    out = []
    for ev in rows:
        report = ev.report or {}
        out.append(EvaluationSummary(
            id=ev.id,
            candidate_id=ev.candidate_id,
            candidate_name=ev.candidate.full_name or ev.candidate.resume_url or "Unknown",
            status=ev.status.value,
            score=ev.score,
            headline=report.get("headline"),
            recommendation=report.get("recommendation"),
        ))
    return out


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationDetail)
def get_detail(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ev = db.get(Evaluation, evaluation_id)
    # 404 on missing OR not-owned (via the parent job) — prevents IDOR.
    if not ev or ev.job.owner_id != user.id:
        raise ResourceNotFoundError("Evaluation not found.")
    return EvaluationDetail(
        id=ev.id,
        candidate_name=ev.candidate.full_name or "Unknown",
        candidate_email=ev.candidate.email or "",
        status=ev.status.value,
        score=ev.score,
        parsed_resume=ev.parsed_resume,
        match_analysis=ev.match_analysis,
        score_detail=ev.score_detail,
        report=ev.report,
        questions=[QuestionOut.model_validate(q) for q in ev.questions],
        error=ev.error,
    )
