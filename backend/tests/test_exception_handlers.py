"""Centralized exception handlers produce a consistent JSON envelope."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import (
    LLMError, ResourceNotFoundError, register_exception_handlers,
)


@pytest.fixture
def boom_client():
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/db")
    def _db():
        raise SQLAlchemyError("connection reset")

    @app.get("/llm")
    def _llm():
        raise LLMError("provider timeout")

    @app.get("/notfound")
    def _nf():
        raise ResourceNotFoundError("missing thing")

    @app.get("/unexpected")
    def _unexpected():
        raise RuntimeError("internal secret detail")

    return TestClient(app, raise_server_exceptions=False)


def _assert_envelope(body):
    assert set(body.keys()) == {"success", "error", "message"}
    assert body["success"] is False
    assert isinstance(body["error"], str) and body["error"]
    assert isinstance(body["message"], str) and body["message"]


def test_database_error(boom_client):
    r = boom_client.get("/db")
    assert r.status_code == 500
    body = r.json()
    _assert_envelope(body)
    assert body["error"] == "database_error"
    # raw driver detail must not leak
    assert "connection reset" not in body["message"]


def test_llm_error(boom_client):
    r = boom_client.get("/llm")
    assert r.status_code == 502
    body = r.json()
    _assert_envelope(body)
    assert body["error"] == "llm_error"
    assert body["message"] == "provider timeout"


def test_not_found_error(boom_client):
    r = boom_client.get("/notfound")
    assert r.status_code == 404
    body = r.json()
    _assert_envelope(body)
    assert body["error"] == "not_found"
    assert body["message"] == "missing thing"


def test_unexpected_error_is_generic(boom_client):
    r = boom_client.get("/unexpected")
    assert r.status_code == 500
    body = r.json()
    _assert_envelope(body)
    assert body["error"] == "internal_error"
    # internal exception text must never reach the client
    assert "internal secret detail" not in body["message"]
