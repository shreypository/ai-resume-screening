"""search_service — semantic search (F3), similar (F5), shortlist (F6), global chat (F4)."""
import pytest

import app.core.config as cfg
from app.core.embeddings import MockEmbeddingProvider
from app.services import retrieval_service as rs
from app.services import search_service as ss
from tests._intel_factories import view


@pytest.fixture
def provider():
    return MockEmbeddingProvider(dim=512)


def _doc(eid, name, skills, score=75, missing=None, rec="advance"):
    v = view(evaluation_id=eid, name=name, skills=skills, matched_skills=skills,
             missing_skills=missing or [], score=score, recommendation=rec)
    return rs.build_document(v, "")


@pytest.fixture
def pool():
    return [
        _doc("be", "Backend Bob", ["FastAPI", "Docker", "PostgreSQL", "Python"], score=88),
        _doc("fe", "Frontend Fay", ["React", "CSS", "HTML", "JavaScript"], score=70),
        _doc("de", "Data Dan", ["Spark", "Kafka", "Hadoop", "Python"], score=80),
        _doc("ml", "ML Mia", ["TensorFlow", "PyTorch", "Python", "Machine Learning"], score=65),
    ]


# --- semantic search ---
def test_semantic_search_returns_ranked_with_explanation(provider, pool):
    out = ss.semantic_search(provider, pool, "fastapi developer with docker")
    assert out["results"][0]["name"] == "Backend Bob"
    assert out["results"][0]["similarity"] > 0
    assert "explanation" in out["results"][0]
    assert out["total"] == 4


def test_semantic_search_data_engineer_query(provider, pool):
    out = ss.semantic_search(provider, pool, "data engineer with spark and kafka")
    assert out["results"][0]["name"] == "Data Dan"


def test_semantic_search_pagination(provider, pool):
    page1 = ss.semantic_search(provider, pool, "python", limit=2, offset=0)
    page2 = ss.semantic_search(provider, pool, "python", limit=2, offset=2)
    assert len(page1["results"]) == 2
    assert len(page2["results"]) == 2
    ids1 = {r["evaluation_id"] for r in page1["results"]}
    ids2 = {r["evaluation_id"] for r in page2["results"]}
    assert ids1.isdisjoint(ids2)


def test_semantic_search_explanation_has_keyword(provider, pool):
    out = ss.semantic_search(provider, pool, "fastapi docker")
    exp = out["results"][0]["explanation"]
    assert any("FastAPI" in r or "Docker" in r for r in exp["reasons"])


def test_semantic_search_empty_pool(provider):
    out = ss.semantic_search(provider, [], "anything")
    assert out["total"] == 0
    assert out["results"] == []


# --- similar candidates ---
def test_similar_excludes_self(provider, pool):
    out = ss.similar_candidates(provider, pool, "be", limit=3)
    assert out["found"] is True
    assert all(r["evaluation_id"] != "be" for r in out["results"])


def test_similar_finds_shared_skills(provider, pool):
    # Data Dan and ML Mia both have Python -> shared skills surface.
    out = ss.similar_candidates(provider, pool, "de", limit=3)
    mia = next((r for r in out["results"] if r["evaluation_id"] == "ml"), None)
    assert mia is not None
    assert "Python" in mia["shared_skills"]


def test_similar_unknown_target(provider, pool):
    out = ss.similar_candidates(provider, pool, "nope", limit=3)
    assert out["found"] is False
    assert out["results"] == []


def test_similar_respects_limit(provider, pool):
    out = ss.similar_candidates(provider, pool, "be", limit=1)
    assert len(out["results"]) == 1


# --- smart shortlist ---
def test_shortlist_combined_ranking(provider, pool):
    out = ss.smart_shortlist(provider, pool, "backend fastapi docker")
    top = out["results"][0]
    assert top["name"] == "Backend Bob"
    assert "components" in top
    assert set(top["components"]) == {"similarity", "score_norm", "skill_overlap"}


def test_shortlist_combined_score_in_unit_range(provider, pool):
    out = ss.smart_shortlist(provider, pool, "python data spark")
    for r in out["results"]:
        assert 0.0 <= r["combined_score"] <= 1.0


def test_shortlist_respects_limit_and_weights(provider, pool):
    out = ss.smart_shortlist(provider, pool, "python", limit=2,
                             weights={"similarity": 0.0, "score": 1.0, "skills": 0.0})
    assert len(out["results"]) == 2
    # pure score weighting -> Backend Bob (88) ranks first
    assert out["results"][0]["name"] == "Backend Bob"


def test_shortlist_is_deterministic(provider, pool):
    a = ss.smart_shortlist(provider, pool, "backend docker")
    b = ss.smart_shortlist(provider, pool, "backend docker")
    assert [r["evaluation_id"] for r in a["results"]] == [r["evaluation_id"] for r in b["results"]]


# --- global chat (mock) ---
@pytest.fixture
def mock_llm(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    cfg.get_settings.cache_clear()
    yield
    cfg.get_settings.cache_clear()


def test_global_chat_retrieves_and_answers(provider, pool, mock_llm):
    out = ss.global_chat(provider, pool, "Which candidates know Kafka?")
    assert "Data Dan" in out["answer"]
    assert len(out["retrieved"]) > 0
    assert out["question"].startswith("Which")


def test_global_chat_strongest_backend(provider, pool, mock_llm):
    out = ss.global_chat(provider, pool, "Who has the strongest backend experience?")
    assert "Backend Bob" in out["answer"]


def test_global_chat_empty_pool(provider, mock_llm):
    out = ss.global_chat(provider, [], "anyone?")
    assert "No candidates" in out["answer"]
    assert out["retrieved"] == []


def test_global_chat_role_fit_lists_candidates(provider, pool, mock_llm):
    out = ss.global_chat(provider, pool, "Which candidates suit a Data Engineer role?")
    assert out["retrieved"][0]["name"]  # ranked retrieval happened
    assert isinstance(out["answer"], str) and out["answer"]
