"""Tests for the offline mock LLM provider (LLM_PROVIDER=mock).

Covers: provider initialization/wiring, full pipeline execution with zero
network calls, deterministic & repeatable scoring, and report generation.
"""
from __future__ import annotations

import pytest

import app.core.config as cfg
from app.agents.orchestrator import run_screening
from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.core.llm import structured_llm
from app.core.mock_llm import mock_structured_llm
from app.schemas.agent_io import (
    MatchAnalysis, ParsedResume, Recommendation,
    ScoreResult, ScreeningReport,
)

RESUME = """\
Ada Lovelace
ada@example.com | +1 415-555-0100 | San Francisco, CA

Summary
Senior backend engineer.

Experience
Senior Engineer at Acme Corp 2019 - Present
  Built Python services on AWS with PostgreSQL and Docker.
Engineer at Globex 2016 - 2019
  REST APIs in Java.

Education
B.S. Computer Science, MIT 2016

Skills
Python, AWS, PostgreSQL, Docker, Java, SQL, Kubernetes
"""

JOB = {
    "title": "Senior Backend Engineer",
    "description": "Build scalable Python services on AWS.",
    "required_skills": ["Python", "AWS", "PostgreSQL", "GraphQL"],
    "min_years": 5,
    "seniority": "senior",
}


@pytest.fixture
def mock_provider(monkeypatch):
    """Force LLM_PROVIDER=mock for the live pipeline tests.

    `structured_llm` reads `get_settings().llm_provider` at invoke time, so we
    set the env var and clear the (lru_cached) settings before and after.
    """
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    cfg.get_settings.cache_clear()
    yield
    cfg.get_settings.cache_clear()


# --------------------------------------------------------------------------- #
# Configuration / initialization
# --------------------------------------------------------------------------- #
def test_mock_provider_needs_no_api_key():
    # mock must pass validation with no Anthropic/OpenAI key set.
    Settings(
        database_url="x", llm_provider="mock",
        anthropic_api_key="", openai_api_key="",
    ).assert_valid()


def test_mock_still_requires_database_url():
    s = Settings(database_url="", llm_provider="mock")
    with pytest.raises(ConfigurationError) as exc:
        s.assert_valid()
    assert "DATABASE_URL" in str(exc.value)


def test_structured_llm_routes_to_mock(mock_provider):
    runnable = structured_llm(ParsedResume, reasoning=False)
    # the mock returns a RunnableLambda; invoking it yields a ParsedResume
    out = runnable.invoke("<resume>\nAda Lovelace\npython\n</resume>")
    assert isinstance(out, ParsedResume)


def test_mock_rejects_unknown_schema():
    from pydantic import BaseModel

    class Unknown(BaseModel):
        x: int = 0

    with pytest.raises(ValueError):
        mock_structured_llm(Unknown)


# --------------------------------------------------------------------------- #
# Individual mock agents
# --------------------------------------------------------------------------- #
def test_mock_parser_extracts_fields():
    parsed = mock_structured_llm(ParsedResume).invoke(f"<resume>\n{RESUME}\n</resume>")
    assert parsed.full_name == "Ada Lovelace"
    assert parsed.email == "ada@example.com"
    assert "Python" in parsed.skills
    assert "AWS" in parsed.skills
    assert parsed.experience  # at least one role detected
    assert parsed.education   # MIT / B.S. detected
    assert parsed.total_years_experience > 0


def test_mock_matcher_keyword_overlap():
    human = (
        "JOB\nTitle: x\nSeniority: senior\nMin years: 5\n"
        "Required skills: Python, AWS, PostgreSQL, GraphQL\nDescription:\nx\n\n"
        "CANDIDATE\nTotal years: 7\nSkills: Python, AWS, PostgreSQL, Docker\n"
        "Experience: x\nSummary: x"
    )
    ma = mock_structured_llm(MatchAnalysis).invoke(human)
    assert set(ma.matched_skills) == {"Python", "AWS", "PostgreSQL"}
    assert ma.missing_skills == ["GraphQL"]
    assert ma.seniority_fit == "match"


# --------------------------------------------------------------------------- #
# Deterministic scoring
# --------------------------------------------------------------------------- #
def test_mock_scoring_is_repeatable(mock_provider):
    out1 = run_screening(RESUME, JOB)
    out2 = run_screening(RESUME, JOB)
    assert out1["score"].overall == out2["score"].overall
    assert out1["score"].breakdown.model_dump() == out2["score"].breakdown.model_dump()
    assert out1["report"].recommendation == out2["report"].recommendation


def test_mock_score_in_valid_range(mock_provider):
    out = run_screening(RESUME, JOB)
    s = out["score"]
    assert 0 <= s.overall <= 100
    for dim in ("skills", "experience", "seniority", "education"):
        assert 0 <= getattr(s.breakdown, dim) <= 100


def test_mock_score_reflects_skill_coverage(mock_provider):
    # 3 of 4 required skills present -> skills dimension should be 75.
    out = run_screening(RESUME, JOB)
    assert out["score"].breakdown.skills == 75


# --------------------------------------------------------------------------- #
# Full pipeline + report generation (zero external calls)
# --------------------------------------------------------------------------- #
def test_full_pipeline_runs_offline(mock_provider):
    out = run_screening(RESUME, JOB)
    assert out["errors"] == []
    assert isinstance(out["parsed_resume"], ParsedResume)
    assert isinstance(out["match_analysis"], MatchAnalysis)
    assert isinstance(out["score"], ScoreResult)
    assert isinstance(out["report"], ScreeningReport)
    # interviewer must produce 5-10 questions
    assert 5 <= len(out["interview_questions"]) <= 10


def test_mock_report_recommendation_and_content(mock_provider):
    out = run_screening(RESUME, JOB)
    report = out["report"]
    assert report.recommendation in (
        Recommendation.advance, Recommendation.hold, Recommendation.reject)
    assert report.headline
    assert report.top_strengths
    assert str(out["score"].overall) in report.headline


def test_interview_questions_have_categories(mock_provider):
    out = run_screening(RESUME, JOB)
    cats = {q.category.value for q in out["interview_questions"]}
    # the mock mixes technical, behavioral and gap questions
    assert "behavioral" in cats
    assert cats & {"technical", "gap"}
