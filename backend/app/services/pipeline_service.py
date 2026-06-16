"""Glue between the API and the agent graph.

Runs the LangGraph pipeline for one evaluation and persists every agent's output.
Designed to run in a FastAPI BackgroundTask today; the same function body works
unchanged inside a Celery/RQ worker later.

Transaction guarantees
-----------------------
* The status transition to `processing` is its own committed step (so the UI can
  show progress).
* All agent outputs AND the terminal status (`completed`/`failed`) are written in
  a SINGLE final commit — they land together or not at all.
* Any failure rolls the in-flight transaction back (discarding partial writes)
  and records the evaluation as `failed` in a fresh, independent session, so a
  crashed run can never leave a half-written evaluation behind.
"""
from __future__ import annotations

import uuid

from app.agents.orchestrator import run_screening
from app.core.database import SessionLocal
from app.core.events import publish_evaluation_completed
from app.core.logging import get_logger
from app.core.metrics import EVALUATION_SECONDS, EVALUATIONS_PROCESSED, METRICS
from app.models.db_models import (
    Candidate, Evaluation, EvaluationStatus, InterviewQuestionRow,
)

logger = get_logger("app.services.pipeline")


def run_evaluation_task(payload: dict) -> None:
    """Queue handler entrypoint: parse the job payload and run the evaluation.

    Registered with the TaskQueue under the name ``"run_evaluation"`` (see
    ``app.main`` lifespan). Kept separate from ``run_evaluation`` so the latter
    stays callable directly with a typed id (tests, background tasks).
    """
    raw = payload.get("evaluation_id")
    if raw is None:
        logger.warning("run_evaluation_task: missing evaluation_id in payload")
        return
    run_evaluation(uuid.UUID(str(raw)))


def _mark_failed(evaluation_id: uuid.UUID, message: str) -> None:
    """Record an evaluation as failed in its own session/transaction.

    Used from the error path so it cannot be poisoned by the (possibly broken)
    session that raised.
    """
    db = SessionLocal()
    try:
        ev = db.get(Evaluation, evaluation_id)
        if ev is None:
            return
        ev.status = EvaluationStatus.failed
        ev.error = message
        job_id = getattr(ev, "job_id", None)
        db.commit()
        logger.warning("db: evaluation %s -> failed (%s)", evaluation_id, message)
        try:
            publish_evaluation_completed(
                evaluation_id, status="failed", score=None, job_id=job_id,
            )
        except Exception:
            logger.exception("failed-event publish failed for %s", evaluation_id)
    except Exception:
        logger.exception("could not mark evaluation %s as failed", evaluation_id)
        db.rollback()
    finally:
        db.close()


def run_evaluation(evaluation_id: uuid.UUID) -> None:
    db = SessionLocal()
    try:
        ev = db.get(Evaluation, evaluation_id)
        if ev is None:
            logger.warning("evaluation %s not found; skipping", evaluation_id)
            return

        # Step 1 (its own commit): mark as processing.
        ev.status = EvaluationStatus.processing
        db.commit()
        logger.info("db: evaluation %s -> processing", evaluation_id)

        candidate = db.get(Candidate, ev.candidate_id)
        job = ev.job
        job_dict = {
            "title": job.title,
            "description": job.description,
            "required_skills": job.required_skills or [],
            "min_years": job.min_years,
            "seniority": job.seniority,
        }

        with METRICS.timer(EVALUATION_SECONDS):
            final = run_screening(candidate.raw_text, job_dict)

        # Step 2 (single atomic commit): all agent outputs + terminal status.
        parsed = final.get("parsed_resume")
        if parsed is not None:
            ev.parsed_resume = parsed.model_dump()
            if not candidate.full_name and parsed.full_name:
                candidate.full_name = parsed.full_name
            if not candidate.email and parsed.email:
                candidate.email = parsed.email

        if (ma := final.get("match_analysis")) is not None:
            ev.match_analysis = ma.model_dump()
        if (score := final.get("score")) is not None:
            ev.score = float(score.overall)
            ev.score_detail = score.model_dump()
        if (report := final.get("report")) is not None:
            ev.report = report.model_dump()

        # replace interview questions
        ev.questions.clear()
        for q in final.get("interview_questions") or []:
            ev.questions.append(InterviewQuestionRow(
                category=q.category.value,
                question=q.question,
                rationale=q.rationale,
                what_good_looks_like=q.what_good_looks_like,
            ))

        errors = final.get("errors") or []
        if score is None:
            ev.status = EvaluationStatus.failed
            ev.error = "; ".join(errors) or "pipeline produced no score"
        else:
            ev.status = EvaluationStatus.completed
            ev.error = "; ".join(errors) or None

        db.commit()  # outputs + status together; atomic
        logger.info(
            "db: evaluation %s -> %s (score=%s)",
            evaluation_id, ev.status.value, ev.score,
        )
        # Observability + real-time fan-out. Strictly best-effort and AFTER the
        # commit — a metrics/event failure must never flip a succeeded run to
        # "failed", so it's isolated in its own try/except.
        try:
            METRICS.inc(EVALUATIONS_PROCESSED)
            publish_evaluation_completed(
                evaluation_id, status=ev.status.value, score=ev.score,
                job_id=getattr(ev, "job_id", None),
            )
        except Exception:
            logger.exception("post-commit observability failed for %s", evaluation_id)
    except Exception:
        # Discard anything written in the in-flight transaction, then record the
        # failure in a clean session so no partial state survives.
        logger.exception("evaluation %s crashed; marking failed", evaluation_id)
        try:
            db.rollback()
        except Exception:
            logger.exception("rollback failed for evaluation %s", evaluation_id)
        _mark_failed(evaluation_id, "Internal pipeline error.")
    finally:
        db.close()
