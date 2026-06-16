"""retrieval_service — document building, indexing, search, explanation, cache."""
from app.core.embeddings import MockEmbeddingProvider
from app.services import retrieval_service as rs
from tests._intel_factories import view


def _doc(eid, name, skills, summary="", resume=""):
    v = view(evaluation_id=eid, name=name, skills=skills, matched_skills=skills,
             summary=summary, missing_skills=[])
    return rs.build_document(v, resume)


def test_profile_text_includes_skills_and_summary():
    v = view(name="Ada", skills=["Python", "AWS"], summary="Backend engineer")
    txt = rs.profile_text(v, "resume body here")
    assert "Python" in txt and "AWS" in txt
    assert "Backend engineer" in txt
    assert "resume body here" in txt


def test_build_document_shape():
    d = _doc("e1", "Ada", ["Python"])
    assert d["id"] == "e1"
    assert d["metadata"]["name"] == "Ada"
    assert d["metadata"]["skills"] == ["Python"]
    assert isinstance(d["text"], str)


def test_build_index_embeds_all_docs():
    p = MockEmbeddingProvider(dim=128)
    docs = [_doc("a", "A", ["Python"]), _doc("b", "B", ["Java"])]
    store = rs.build_index(p, docs)
    assert len(store) == 2
    assert store.get("a") is not None


def test_search_ranks_relevant_first():
    p = MockEmbeddingProvider(dim=512)
    docs = [
        _doc("be", "Backend Bob", ["FastAPI", "Docker", "PostgreSQL"]),
        _doc("fe", "Frontend Fay", ["React", "CSS", "HTML"]),
        _doc("de", "Data Dan", ["Spark", "Kafka", "Hadoop"]),
    ]
    store = rs.build_index(p, docs)
    matches = rs.search(p, store, "fastapi developer with docker", k=3)
    assert matches[0].id == "be"


def test_search_filter_by_metadata():
    p = MockEmbeddingProvider(dim=256)
    docs = [_doc("a", "A", ["Python"]), _doc("b", "B", ["Python"])]
    docs[0]["metadata"]["recommendation"] = "advance"
    docs[1]["metadata"]["recommendation"] = "reject"
    store = rs.build_index(p, docs)
    res = rs.search(p, store, "python", k=10, filters={"recommendation": "advance"})
    assert {m.id for m in res} == {"a"}


def test_explain_match_lists_keyword_hits():
    md = {"skills": ["FastAPI", "Docker"], "matched_skills": ["FastAPI"],
          "summary": "backend services"}
    exp = rs.explain_match("fastapi developer with docker", md, 0.87)
    joined = " ".join(exp["reasons"]).lower()
    assert "fastapi" in joined
    assert "docker" in joined
    assert exp["similarity"] == 0.87
    assert "FastAPI" in exp["matched_terms"]


def test_explain_match_semantic_fallback_when_no_keywords():
    md = {"skills": ["Python"], "matched_skills": [], "summary": ""}
    exp = rs.explain_match("welding and carpentry", md, 0.1)
    assert any("semantically similar" in r.lower() for r in exp["reasons"])


def test_build_context_summarizes_candidates():
    p = MockEmbeddingProvider(dim=128)
    docs = [_doc("a", "Ada", ["Python"]), _doc("b", "Bob", ["Java"])]
    store = rs.build_index(p, docs)
    ctx = rs.build_context(store.query(p.embed_one("python"), k=2))
    assert "Ada" in ctx
    assert "similarity" in ctx


def test_build_context_empty():
    assert "No candidates" in rs.build_context([])


def test_embedding_cache_returns_same_object():
    rs.clear_embedding_cache()
    p = MockEmbeddingProvider(dim=64)
    v1 = rs.embed_cached(p, "python aws")
    v2 = rs.embed_cached(p, "python aws")
    assert v1 is v2  # served from cache (same object)
    rs.clear_embedding_cache()
