"""HTTP contract tests for the Phase 5 intelligence endpoints.

These exercise auth/ownership (404 envelopes) and request validation (422) via
the faked DB + stubbed current user. The deeper analysis logic is covered by the
service unit tests; here we verify the routes wire up and guard correctly.
"""
import uuid


# --- comparison ---
def test_compare_requires_at_least_two_ids(client):
    r = client.post(f"/jobs/{uuid.uuid4()}/compare",
                    json={"evaluation_ids": [str(uuid.uuid4())]})
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


def test_compare_unknown_job_returns_404(client):
    r = client.post(f"/jobs/{uuid.uuid4()}/compare",
                    json={"evaluation_ids": [str(uuid.uuid4()), str(uuid.uuid4())]})
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


def test_explain_ranking_rejects_identical_ids(client):
    eid = str(uuid.uuid4())
    r = client.post(f"/jobs/{uuid.uuid4()}/explain-ranking",
                    json={"evaluation_id_a": eid, "evaluation_id_b": eid})
    assert r.status_code == 422


def test_explain_ranking_unknown_job_404(client):
    r = client.post(f"/jobs/{uuid.uuid4()}/explain-ranking",
                    json={"evaluation_id_a": str(uuid.uuid4()),
                          "evaluation_id_b": str(uuid.uuid4())})
    assert r.status_code == 404


# --- analytics / insights ---
def test_analytics_unknown_job_404(client):
    r = client.get(f"/jobs/{uuid.uuid4()}/analytics")
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


def test_insights_unknown_job_404(client):
    r = client.get(f"/jobs/{uuid.uuid4()}/insights")
    assert r.status_code == 404


# --- skill gap ---
def test_skill_gap_unknown_evaluation_404(client):
    r = client.get(f"/evaluations/{uuid.uuid4()}/skill-gap")
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


# --- chat ---
def test_chat_history_unknown_evaluation_404(client):
    r = client.get(f"/evaluations/{uuid.uuid4()}/chat")
    assert r.status_code == 404


def test_chat_ask_blank_question_422(client):
    r = client.post(f"/evaluations/{uuid.uuid4()}/chat", json={"question": "   "})
    assert r.status_code == 422


def test_chat_ask_unknown_evaluation_404(client):
    r = client.post(f"/evaluations/{uuid.uuid4()}/chat",
                    json={"question": "Summarize this candidate"})
    assert r.status_code == 404


# --- auth required (no override): use auth_client which runs real auth dep ---
def test_compare_requires_auth(auth_client):
    r = auth_client.post(f"/jobs/{uuid.uuid4()}/compare",
                         json={"evaluation_ids": [str(uuid.uuid4()), str(uuid.uuid4())]})
    assert r.status_code == 401


def test_analytics_requires_auth(auth_client):
    r = auth_client.get(f"/jobs/{uuid.uuid4()}/analytics")
    assert r.status_code == 401
