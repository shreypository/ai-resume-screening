"""candidate_view.build_view — projecting ORM rows to the shared view dict."""
from types import SimpleNamespace
import uuid

from app.services.candidate_view import build_view
from tests._intel_factories import fake_evaluation


def test_build_view_extracts_all_sections():
    ev = fake_evaluation(name="Ada", score=82, matched=["Python"], missing=["Go"])
    v = build_view(ev)
    assert v["name"] == "Ada"
    assert v["score"] == 82
    assert v["matched_skills"] == ["Python"]
    assert v["missing_skills"] == ["Go"]
    assert v["breakdown"]["skills"] == 80
    assert v["seniority_fit"] == "match"
    assert v["recommendation"] == "advance"


def test_build_view_handles_pending_evaluation():
    # No jsonb sections yet (pending/failed) -> safe empty defaults.
    ev = SimpleNamespace(
        id=uuid.uuid4(), candidate_id=uuid.uuid4(),
        candidate=SimpleNamespace(full_name="", resume_url="cv.pdf", raw_text=""),
        status=SimpleNamespace(value="pending"), score=None,
        match_analysis=None, score_detail=None, report=None, parsed_resume=None,
    )
    v = build_view(ev)
    assert v["score"] is None
    assert v["matched_skills"] == []
    assert v["breakdown"] == {"skills": 0, "experience": 0, "seniority": 0, "education": 0}
    assert v["name"] == "cv.pdf"  # falls back to resume_url
    assert v["recommendation"] is None


def test_build_view_name_falls_back_to_parsed():
    ev = fake_evaluation(name="")
    ev.candidate.full_name = ""
    ev.candidate.resume_url = ""
    ev.parsed_resume["full_name"] = "Parsed Name"
    assert build_view(ev)["name"] == "Parsed Name"
