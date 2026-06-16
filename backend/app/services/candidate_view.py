"""Normalized candidate view shared by the recruiter-intelligence services.

The comparison, analytics, insights and explanation services all need the same
slice of an evaluation — score, breakdown, matched/missing skills, etc. Rather
than each service reaching into ORM rows and jsonb blobs (and rather than the
services depending on SQLAlchemy at all), the routes build a list of plain
``dict`` views with :func:`build_view` and hand those to the services.

That keeps business logic out of the routes, keeps the services pure and
trivially unit-testable (a test just constructs dicts), and means the mock and
real LLM providers feed the exact same shapes.
"""
from __future__ import annotations

from typing import Any


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def build_view(ev) -> dict:
    """Project a SQLAlchemy ``Evaluation`` row into the shared view dict.

    Tolerates missing/None jsonb sections (a pending or failed evaluation) by
    falling back to empty defaults, so callers never have to null-check.
    """
    ma = ev.match_analysis or {}
    sd = ev.score_detail or {}
    report = ev.report or {}
    parsed = ev.parsed_resume or {}
    breakdown = sd.get("breakdown") or {}

    candidate = getattr(ev, "candidate", None)
    name = (
        (getattr(candidate, "full_name", "") if candidate else "")
        or parsed.get("full_name")
        or (getattr(candidate, "resume_url", "") if candidate else "")
        or "Unknown"
    )

    return {
        "evaluation_id": str(ev.id),
        "candidate_id": str(getattr(ev, "candidate_id", "")) or None,
        "name": name,
        "status": ev.status.value if hasattr(ev.status, "value") else str(ev.status),
        "score": ev.score,
        "breakdown": {
            "skills": int(breakdown.get("skills", 0) or 0),
            "experience": int(breakdown.get("experience", 0) or 0),
            "seniority": int(breakdown.get("seniority", 0) or 0),
            "education": int(breakdown.get("education", 0) or 0),
        },
        "matched_skills": _as_list(ma.get("matched_skills")),
        "missing_skills": _as_list(ma.get("missing_skills")),
        "transferable_skills": _as_list(ma.get("transferable_skills")),
        "strengths": _as_list(ma.get("strengths")),
        "concerns": _as_list(ma.get("concerns")),
        "experience_relevance": int(ma.get("experience_relevance", 0) or 0),
        "seniority_fit": ma.get("seniority_fit", "unknown") or "unknown",
        "recommendation": report.get("recommendation"),
        "headline": report.get("headline", "") or "",
        "summary": report.get("summary", "") or "",
        "total_years": float(parsed.get("total_years_experience", 0) or 0),
        "skills": _as_list(parsed.get("skills")),
    }
