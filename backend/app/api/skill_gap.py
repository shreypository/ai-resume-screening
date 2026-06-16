"""Phase 5 — Skill Gap Analysis (Feature 3)."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ResourceNotFoundError
from app.models.db_models import Evaluation, User
from app.services.candidate_view import build_view
from app.services.skill_gap_service import analyze_skill_gap

router = APIRouter(tags=["intelligence"])


@router.get("/evaluations/{evaluation_id}/skill-gap")
def skill_gap(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ev = db.get(Evaluation, evaluation_id)
    # 404 on missing or not-owned (via the parent job) — prevents IDOR.
    if not ev or ev.job.owner_id != user.id:
        raise ResourceNotFoundError("Evaluation not found.")
    return analyze_skill_gap(build_view(ev))
