"""chat_service + mock_chat_answer — AI Resume Chat (F2), offline path."""
import pytest

import app.core.config as cfg
from app.core.mock_llm import mock_chat_answer
from app.services.chat_service import build_chat_context, generate_chat_answer
from tests._intel_factories import fake_evaluation, view


@pytest.fixture
def mock_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    cfg.get_settings.cache_clear()
    yield
    cfg.get_settings.cache_clear()


def _ctx(**kw):
    v = view(**kw)
    v["resume_text"] = kw.get("resume_text", "")
    return v


def test_mock_answer_is_deterministic():
    ctx = _ctx()
    q = "What concerns would you have hiring this candidate?"
    assert mock_chat_answer(ctx, q) == mock_chat_answer(ctx, q)


def test_mock_answer_leadership_with_signal():
    ctx = _ctx(strengths=["Led a team of 10"], resume_text="Led the backend team as a manager")
    ans = mock_chat_answer(ctx, "What leadership experience does this candidate have?")
    assert "leadership signals" in ans.lower()


def test_mock_answer_leadership_without_signal():
    ctx = _ctx(name="Sam", strengths=["Wrote Python"], resume_text="Wrote code")
    ans = mock_chat_answer(ctx, "Describe their leadership experience")
    assert "no explicit leadership" in ans.lower()


def test_mock_answer_backend_lists_matched_skills():
    ctx = _ctx(matched_skills=["Python", "PostgreSQL"])
    ans = mock_chat_answer(ctx, "What projects demonstrate backend engineering?")
    assert "Python" in ans and "PostgreSQL" in ans


def test_mock_answer_concerns_uses_concerns_and_missing():
    ctx = _ctx(concerns=["No Kafka experience"], missing_skills=["Kafka"], score=55)
    ans = mock_chat_answer(ctx, "What concerns would you have?")
    assert "Kafka" in ans
    assert "55" in ans


def test_mock_answer_summary_30_seconds():
    ctx = _ctx(name="Ada", headline="Strong fit", score=88, recommendation="advance")
    ans = mock_chat_answer(ctx, "Summarize this resume in 30 seconds.")
    assert "Ada" in ans
    assert "88" in ans


def test_mock_answer_fit_reflects_score():
    strong = mock_chat_answer(_ctx(score=85), "Would this candidate succeed in this role?")
    weak = mock_chat_answer(_ctx(score=30), "Would this candidate succeed in this role?")
    assert "strong fit" in strong.lower()
    assert "weak fit" in weak.lower()


def test_mock_answer_general_fallback():
    ans = mock_chat_answer(_ctx(score=70), "Tell me something random about xyz")
    assert "70" in ans


def test_generate_chat_answer_routes_to_mock(mock_provider):
    ctx = _ctx(name="Ada", score=88)
    ans = generate_chat_answer(ctx, "Summarize in 30 seconds", history=[])
    assert isinstance(ans, str) and "Ada" in ans


def test_build_chat_context_includes_resume_and_job(mock_provider):
    ev = fake_evaluation(name="Ada", resume_text="Ada Lovelace, backend engineer")
    job = type("J", (), {"title": "Backend Engineer"})()
    ctx = build_chat_context(ev, job)
    assert ctx["name"] == "Ada"
    assert "Ada Lovelace" in ctx["resume_text"]
    assert ctx["job_title"] == "Backend Engineer"


def test_build_chat_context_truncates_long_resume(mock_provider):
    ev = fake_evaluation(resume_text="x" * 10000)
    ctx = build_chat_context(ev, None)
    assert len(ctx["resume_text"]) <= 6000
