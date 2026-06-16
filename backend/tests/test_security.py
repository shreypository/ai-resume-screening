"""Security middleware: headers, rate limiting, request-size cap."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.middleware import (
    RateLimitMiddleware, RequestSizeLimitMiddleware, SecurityHeadersMiddleware,
)


def _mini_app(middleware, **kwargs):
    app = FastAPI()
    app.add_middleware(middleware, **kwargs)

    @app.get("/x")
    def _x():
        return {"ok": True}

    @app.post("/x")
    def _xp():
        return {"ok": True}

    return TestClient(app, raise_server_exceptions=False)


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "no-referrer"
    assert "Content-Security-Policy" in r.headers
    assert "Strict-Transport-Security" in r.headers


def test_security_headers_middleware_unit():
    c = _mini_app(SecurityHeadersMiddleware)
    r = c.get("/x")
    assert r.status_code == 200
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_rate_limit_blocks_after_threshold():
    c = _mini_app(RateLimitMiddleware, enabled=True, default_limit=2, window=60)
    assert c.get("/x").status_code == 200
    assert c.get("/x").status_code == 200
    r = c.get("/x")  # third call in the window
    assert r.status_code == 429
    body = r.json()
    assert body["success"] is False
    assert body["error"] == "rate_limited"


def test_rate_limit_disabled_passes_through():
    c = _mini_app(RateLimitMiddleware, enabled=False, default_limit=1, window=60)
    for _ in range(5):
        assert c.get("/x").status_code == 200


def test_request_size_limit_rejects_large_body():
    c = _mini_app(RequestSizeLimitMiddleware, max_mb=1)
    r = c.post("/x", content=b"x" * (1024 * 1024 + 1024))
    assert r.status_code == 413
    assert r.json()["error"] == "request_too_large"


def test_request_size_limit_allows_small_body():
    c = _mini_app(RequestSizeLimitMiddleware, max_mb=1)
    r = c.post("/x", content=b"small")
    assert r.status_code == 200
