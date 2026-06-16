"""Data-access helper: load a recruiter's candidate documents for retrieval.

Shared by the semantic-search, similar-candidates, global-chat and shortlist
routes so the ownership-scoped query + document construction live in exactly one
place (routes stay thin, logic isn't duplicated).
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.db_models import Evaluation, EvaluationStatus, Job
from app.services.candidate_view import build_view
from app.services.retrieval_service import build_document


def load_owner_documents(db: Session, owner_id: uuid.UUID, *, dedupe: bool = True) -> list[dict]:
    """All completed-evaluation candidate documents owned by ``owner_id``.

    Scoped via the parent job's owner (ownership enforcement). De-duplicates by
    candidate so a person evaluated for several roles appears once in the pool.
    """
    rows = (
        db.query(Evaluation)
        .join(Job, Evaluation.job_id == Job.id)
        .filter(Job.owner_id == owner_id,
                Evaluation.status == EvaluationStatus.completed)
        .all()
    )
    docs: list[dict] = []
    seen: set = set()
    for ev in rows:
        view = build_view(ev)
        cid = view.get("candidate_id")
        if dedupe and cid in seen:
            continue
        seen.add(cid)
        resume_text = getattr(getattr(ev, "candidate", None), "raw_text", "") or ""
        docs.append(build_document(view, resume_text))
    return docs
