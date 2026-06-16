"""Tests the LangGraph wiring and the deterministic scorer without real LLM calls.

Agent LLM calls are replaced with a RunnableLambda that returns a canned
structured output, so `prompt | structured_llm(...)` composes normally and
`.invoke()` returns our fixture. The scorer's *weighting* is pure Python, so we
assert the overall score exactly.
"""
from langchain_core.runnables import RunnableLambda

import app.agents.interviewer_agent as interviewer_mod
import app.agents.matcher_agent as matcher_mod
import app.agents.parser_agent as parser_mod
import app.agents.reporter_agent as reporter_mod
import app.agents.scorer_agent as scorer_mod
from app.agents.scorer_agent import WEIGHTS, score_candidate
from app.schemas.agent_io import (
    InterviewQuestion, InterviewQuestionSet, MatchAnalysis, ParsedResume,
    QuestionCategory, Recommendation, ScoreBreakdown, ScoreResult, ScreeningReport,
)


def _fake(value):
    """structured_llm replacement: a runnable that ignores input, returns `value`."""
    return lambda *a, **k: RunnableLambda(lambda _inp: value)


def test_score_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_scorer_weighting_is_deterministic(monkeypatch):
    breakdown = ScoreBreakdown(skills=80, experience=60, seniority=100, education=40)
    monkeypatch.setattr(scorer_mod, "structured_llm",
        _fake(ScoreResult(overall=0, breakdown=breakdown, rationale="ok")))

    state = {
        "match_analysis": MatchAnalysis(experience_relevance=60, seniority_fit="match"),
        "job": {"required_skills": ["python"], "seniority": "mid"},
    }
    out = score_candidate(state)
    expected = round(80 * 0.40 + 60 * 0.30 + 100 * 0.20 + 40 * 0.10)  # 74
    assert out["score"].overall == expected == 74


def test_full_graph_runs_with_fakes(monkeypatch):
    from app.agents import orchestrator

    monkeypatch.setattr(parser_mod, "structured_llm",
        _fake(ParsedResume(full_name="Ada", skills=["python"], total_years_experience=5)))
    monkeypatch.setattr(matcher_mod, "structured_llm",
        _fake(MatchAnalysis(matched_skills=["python"], experience_relevance=70, seniority_fit="match")))
    monkeypatch.setattr(scorer_mod, "structured_llm",
        _fake(ScoreResult(overall=0, breakdown=ScoreBreakdown(skills=80, experience=70, seniority=80, education=60), rationale="ok")))
    monkeypatch.setattr(interviewer_mod, "structured_llm",
        _fake(InterviewQuestionSet(questions=[InterviewQuestion(category=QuestionCategory.technical, question="Explain the GIL")])))
    monkeypatch.setattr(reporter_mod, "structured_llm",
        _fake(ScreeningReport(headline="Strong fit", recommendation=Recommendation.advance)))

    graph = orchestrator._build_graph()  # rebuild so nodes close over patched modules
    final = graph.invoke({
        "raw_resume_text": "Ada Lovelace, Python dev",
        "job": {"required_skills": ["python"], "seniority": "mid"},
        "errors": [],
    })

    assert final["parsed_resume"].full_name == "Ada"
    assert final["score"].overall == round(80*0.4 + 70*0.3 + 80*0.2 + 60*0.1)  # 75
    assert final["report"].recommendation == Recommendation.advance
    assert len(final["interview_questions"]) == 1
    assert final["errors"] == []
