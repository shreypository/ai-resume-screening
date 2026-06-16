"""VectorStore abstraction — InMemory cosine search, filtering, ordering."""
import pytest

from app.core.vector_store import (
    InMemoryVectorStore, Match, PgVectorStore, VectorRecord, cosine_similarity,
)


def _store():
    s = InMemoryVectorStore()
    s.upsert(VectorRecord("a", [1.0, 0.0, 0.0], {"status": "completed", "job_id": "j1"}))
    s.upsert(VectorRecord("b", [0.0, 1.0, 0.0], {"status": "completed", "job_id": "j2"}))
    s.upsert(VectorRecord("c", [1.0, 1.0, 0.0], {"status": "failed", "job_id": "j1"}))
    return s


def test_cosine_basic():
    assert cosine_similarity([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)


def test_cosine_handles_zero_and_mismatch():
    assert cosine_similarity([0, 0], [1, 1]) == 0.0
    assert cosine_similarity([1, 2, 3], [1, 2]) == 0.0


def test_upsert_and_len():
    s = _store()
    assert len(s) == 3


def test_upsert_overwrites_same_id():
    s = InMemoryVectorStore()
    s.upsert(VectorRecord("a", [1.0, 0.0]))
    s.upsert(VectorRecord("a", [0.0, 1.0]))
    assert len(s) == 1
    assert s.get("a").vector == [0.0, 1.0]


def test_delete():
    s = _store()
    s.delete("a")
    assert len(s) == 2
    assert s.get("a") is None
    s.delete("missing")  # no error


def test_query_ranks_by_similarity():
    s = _store()
    matches = s.query([1.0, 0.0, 0.0], k=3)
    assert matches[0].id == "a"  # exact direction
    assert isinstance(matches[0], Match)
    assert matches[0].score >= matches[1].score >= matches[2].score


def test_query_respects_k():
    assert len(_store().query([1.0, 1.0, 0.0], k=1)) == 1


def test_query_equality_filter():
    s = _store()
    res = s.query([1.0, 1.0, 0.0], k=10, filters={"status": "completed"})
    assert {m.id for m in res} == {"a", "b"}


def test_query_membership_filter():
    s = _store()
    res = s.query([1.0, 1.0, 0.0], k=10, filters={"job_id": ["j1"]})
    assert {m.id for m in res} == {"a", "c"}


def test_query_tie_break_is_stable():
    s = InMemoryVectorStore()
    s.upsert(VectorRecord("z", [1.0, 0.0]))
    s.upsert(VectorRecord("a", [1.0, 0.0]))
    res = s.query([1.0, 0.0], k=2)
    assert [m.id for m in res] == ["a", "z"]  # equal score -> id asc


def test_upsert_many():
    s = InMemoryVectorStore()
    s.upsert_many([VectorRecord("a", [1.0]), VectorRecord("b", [1.0])])
    assert len(s) == 2


def test_pgvector_is_skeleton():
    store = PgVectorStore(session=None)
    with pytest.raises(NotImplementedError):
        store.upsert(VectorRecord("a", [1.0]))
