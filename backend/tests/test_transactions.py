"""Transaction safety of pipeline_service.run_evaluation (no live DB).

Uses an in-memory fake Session so we can drive commit failures and assert
rollback + failed-marking behavior deterministically.
"""
import uuid

import app.services.pipeline_service as ps
from app.models.db_models import EvaluationStatus
from app.schemas.agent_io import (
    MatchAnalysis, ParsedResume, ScoreBreakdown, ScoreResult, ScreeningReport,
)


class FakeJob:
    title = "Engineer"
    description = "desc"
    required_skills = ["python"]
    min_years = 2
    seniority = "mid"


class FakeCandidate:
    def __init__(self):
        self.full_name = ""
        self.email = ""
        self.raw_text = "resume text"


class FakeEval:
    def __init__(self):
        self.id = uuid.uuid4()
        self.status = EvaluationStatus.pending
        self.error = None
        self.score = None
        self.parsed_resume = None
        self.match_analysis = None
        self.score_detail = None
        self.report = None
        self.candidate = FakeCandidate()
        self.candidate_id = uuid.uuid4()
        self.job = FakeJob()
        self.questions = []


class FakeSession:
    def __init__(self, store, fail_on_commit=None):
        self.store = store
        self.fail_on_commit = fail_on_commit
        self.commit_count = 0
        self.rollbacks = 0
        self.closed = False

    def get(self, model, pk):
        return self.store.get(model.__name__)

    def add(self, obj):
        pass

    def flush(self):
        pass

    def refresh(self, obj):
        pass

    def commit(self):
        self.commit_count += 1
        if self.fail_on_commit is not None and self.commit_count == self.fail_on_commit:
            raise RuntimeError("commit boom")

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def _factory(sessions):
    it = iter(sessions)
    return lambda: next(it)


def _store(ev):
    return {"Evaluation": ev, "Candidate": ev.candidate}


def test_missing_evaluation_is_noop(monkeypatch):
    s1 = FakeSession({})  # get() returns None
    monkeypatch.setattr(ps, "SessionLocal", _factory([s1]))
    called = {"ran": False}

    def screen(*a, **k):
        called["ran"] = True
        return {}

    monkeypatch.setattr(ps, "run_screening", screen)
    ps.run_evaluation(uuid.uuid4())

    assert called["ran"] is False
    assert s1.closed is True


def test_failed_when_screening_raises(monkeypatch):
    ev = FakeEval()
    s1, s2 = FakeSession(_store(ev)), FakeSession(_store(ev))
    monkeypatch.setattr(ps, "SessionLocal", _factory([s1, s2]))

    def boom(*a, **k):
        raise RuntimeError("llm down")

    monkeypatch.setattr(ps, "run_screening", boom)
    ps.run_evaluation(ev.id)

    assert s1.rollbacks >= 1                       # in-flight txn rolled back
    assert ev.status == EvaluationStatus.failed    # marked failed
    assert ev.error == "Internal pipeline error."  # generic, no leak
    assert s1.closed and s2.closed


def test_failed_when_no_score(monkeypatch):
    ev = FakeEval()
    s1 = FakeSession(_store(ev))
    monkeypatch.setattr(ps, "SessionLocal", _factory([s1]))

    final = {
        "errors": ["scorer: no match analysis"],
        "parsed_resume": ParsedResume(full_name="Ada", email="ada@x.com"),
        "match_analysis": MatchAnalysis(),
        "score": None,
        "report": None,
        "interview_questions": [],
    }
    monkeypatch.setattr(ps, "run_screening", lambda *a, **k: final)
    ps.run_evaluation(ev.id)

    assert ev.status == EvaluationStatus.failed
    assert "scorer" in ev.error
    assert ev.parsed_resume is not None        # partial outputs retained...
    assert ev.candidate.full_name == "Ada"     # backfill applied
    assert s1.commit_count == 2                 # processing + final, atomic
    assert s1.rollbacks == 0


def test_rollback_when_final_commit_fails(monkeypatch):
    ev = FakeEval()
    # processing commit (#1) succeeds; the final atomic commit (#2) fails.
    s1 = FakeSession(_store(ev), fail_on_commit=2)
    s2 = FakeSession(_store(ev))
    monkeypatch.setattr(ps, "SessionLocal", _factory([s1, s2]))

    final = {
        "errors": [],
        "parsed_resume": ParsedResume(full_name="Ada"),
        "match_analysis": MatchAnalysis(),
        "score": ScoreResult(
            overall=82,
            breakdown=ScoreBreakdown(skills=80, experience=80, seniority=80, education=80),
            rationale="ok",
        ),
        "report": ScreeningReport(),
        "interview_questions": [],
    }
    monkeypatch.setattr(ps, "run_screening", lambda *a, **k: final)
    ps.run_evaluation(ev.id)

    assert s1.rollbacks >= 1                        # failed commit rolled back
    assert ev.status == EvaluationStatus.failed     # recorded as failed...
    assert ev.error == "Internal pipeline error."   # ...in the fresh session
    assert s2.commit_count == 1
