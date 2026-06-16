"""Phase 6 HTTP contract + talent_pool loader.

Endpoint logic is covered by the service unit tests; here we verify routing,
auth, ownership (404) and validation (422), plus the shared document loader.
"""
import uuid

from app.services.talent_pool import load_owner_documents
from tests._intel_factories import fake_evaluation


# --- talent_pool loader (with a tiny chainable query stub) ---
class _Query:
    def __init__(self, rows):
        self._rows = rows

    def join(self, *a, **k):
        return self

    def filter(self, *a, **k):
        return self

    def all(self):
        return self._rows


class _DB:
    def __init__(self, rows):
        self._rows = rows

    def query(self, model):
        return _Query(self._rows)


def test_load_owner_documents_builds_documents():
    rows = [fake_evaluation(name="Ada", matched=["Python"]),
            fake_evaluation(name="Bob", matched=["Go"])]
    docs = load_owner_documents(_DB(rows), uuid.uuid4())
    assert len(docs) == 2
    names = {d["metadata"]["name"] for d in docs}
    assert names == {"Ada", "Bob"}
    assert all("text" in d and "id" in d for d in docs)


def test_load_owner_documents_dedupes_by_candidate():
    ev = fake_evaluation(name="Ada")
    dup = fake_evaluation(name="Ada")
    dup.candidate_id = ev.candidate_id  # same person, different evaluation
    docs = load_owner_documents(_DB([ev, dup]), uuid.uuid4())
    assert len(docs) == 1


# --- validation (422) ---
def test_semantic_search_requires_query(client):
    r = client.get("/candidates/search")
    assert r.status_code == 422


def test_semantic_search_rejects_bad_limit(client):
    r = client.get("/candidates/search?q=python&limit=999")
    assert r.status_code == 422


def test_global_chat_blank_question_422(client):
    r = client.post("/search/chat", json={"question": "   "})
    assert r.status_code == 422


def test_shortlist_create_validation(client):
    r = client.post("/shortlists", json={"name": "x", "query": "backend"})
    assert r.status_code == 422  # name too short


# --- ownership (404) ---
def test_similar_unknown_evaluation_404(client):
    r = client.get(f"/evaluations/{uuid.uuid4()}/similar")
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


def test_shortlist_get_unknown_404(client):
    r = client.get(f"/shortlists/{uuid.uuid4()}")
    assert r.status_code == 404


def test_shortlist_delete_unknown_404(client):
    r = client.delete(f"/shortlists/{uuid.uuid4()}")
    assert r.status_code == 404


# --- create shortlist success ---
def test_shortlist_create_returns_201(client):
    r = client.post("/shortlists", json={"name": "Backend Engineers", "query": "fastapi docker"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "Backend Engineers"
    assert body["query"] == "fastapi docker"
    assert "id" in body


# --- auth required ---
def test_semantic_search_requires_auth(auth_client):
    r = auth_client.get("/candidates/search?q=python")
    assert r.status_code == 401


def test_global_chat_requires_auth(auth_client):
    r = auth_client.post("/search/chat", json={"question": "who knows kafka?"})
    assert r.status_code == 401


def test_shortlists_list_requires_auth(auth_client):
    r = auth_client.get("/shortlists")
    assert r.status_code == 401
