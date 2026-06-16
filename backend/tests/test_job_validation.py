"""Job request validation (title/description length) + error envelope shape."""
import uuid


def _valid_payload(**over):
    body = {
        "title": "Senior Backend Engineer",
        "description": "Build and operate our agentic screening backend.",
        "required_skills": ["python", "fastapi"],
        "min_years": 5,
        "seniority": "senior",
    }
    body.update(over)
    return body


def test_blank_title_rejected(client):
    r = client.post("/jobs", json=_valid_payload(title="   "))
    assert r.status_code == 422
    body = r.json()
    assert body["success"] is False
    assert body["error"] == "validation_error"
    assert "title" in body["message"]


def test_short_title_rejected(client):
    r = client.post("/jobs", json=_valid_payload(title="x"))
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


def test_long_title_rejected(client):
    r = client.post("/jobs", json=_valid_payload(title="x" * 201))
    assert r.status_code == 422


def test_short_description_rejected(client):
    r = client.post("/jobs", json=_valid_payload(description="tiny"))
    assert r.status_code == 422
    assert "description" in r.json()["message"]


def test_long_description_rejected(client):
    r = client.post("/jobs", json=_valid_payload(description="d" * 5001))
    assert r.status_code == 422


def test_negative_min_years_rejected(client):
    r = client.post("/jobs", json=_valid_payload(min_years=-1))
    assert r.status_code == 422


def test_get_missing_job_returns_404_envelope(client):
    r = client.get(f"/jobs/{uuid.uuid4()}")
    assert r.status_code == 404
    body = r.json()
    assert body == {"success": False, "error": "not_found", "message": "Job not found."}
