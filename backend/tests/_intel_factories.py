"""Test factories for Phase 5 service tests.

Builds lightweight stand-ins for the ORM objects the candidate-view builder
reads, plus ready-made view dicts, so service tests stay pure and fast.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace


def fake_evaluation(
    *, name="Candidate", score=75, status="completed",
    breakdown=None, matched=None, missing=None, transferable=None,
    strengths=None, concerns=None, experience_relevance=70,
    seniority_fit="match", recommendation="advance", headline="Good fit",
    summary="A solid candidate.", total_years=5.0, skills=None, resume_text="",
):
    breakdown = breakdown or {"skills": 80, "experience": 70, "seniority": 90, "education": 70}
    eid = uuid.uuid4()
    cid = uuid.uuid4()
    candidate = SimpleNamespace(full_name=name, resume_url="r.pdf",
                                raw_text=resume_text, email="c@example.com", id=cid)
    return SimpleNamespace(
        id=eid,
        candidate_id=cid,
        candidate=candidate,
        status=SimpleNamespace(value=status),
        score=score,
        match_analysis={
            "matched_skills": matched if matched is not None else ["Python", "AWS"],
            "missing_skills": missing if missing is not None else ["Kafka"],
            "transferable_skills": transferable if transferable is not None else ["Docker"],
            "strengths": strengths if strengths is not None else ["Strong Python"],
            "concerns": concerns if concerns is not None else ["No Kafka"],
            "experience_relevance": experience_relevance,
            "seniority_fit": seniority_fit,
        },
        score_detail={"breakdown": breakdown, "rationale": "because"},
        report={"recommendation": recommendation, "headline": headline, "summary": summary},
        parsed_resume={
            "full_name": name,
            "total_years_experience": total_years,
            "skills": skills if skills is not None else ["Python", "AWS", "Docker"],
        },
    )


def view(**kw) -> dict:
    """A candidate-view dict (what services consume), with sensible defaults."""
    base = {
        "evaluation_id": str(uuid.uuid4()),
        "candidate_id": str(uuid.uuid4()),
        "name": "Candidate",
        "status": "completed",
        "score": 75,
        "breakdown": {"skills": 80, "experience": 70, "seniority": 90, "education": 70},
        "matched_skills": ["Python", "AWS"],
        "missing_skills": ["Kafka"],
        "transferable_skills": ["Docker"],
        "strengths": ["Strong Python"],
        "concerns": ["No Kafka"],
        "experience_relevance": 70,
        "seniority_fit": "match",
        "recommendation": "advance",
        "headline": "Good fit",
        "summary": "A solid candidate.",
        "total_years": 5.0,
        "skills": ["Python", "AWS", "Docker"],
    }
    base.update(kw)
    return base
