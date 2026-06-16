# Phase 1 — Foundation Hardening: Implementation Report

**Date:** 2026-06-15
**Engineer:** Senior Backend Engineer
**Scope:** Backend only (no frontend changes).
**Status:** Implemented. Tests written. (Could not be executed in this environment — no Python runtime installed; see "Verification" below.)

This phase addresses the operability gaps flagged in `BACKEND_AUDIT.md` (no logging, no startup validation, no global error handling, weak input validation) without changing the architecture.

---

## 1. Files changed

### New files
| File | Purpose |
|---|---|
| `backend/app/core/logging.py` | Logging setup, request-logging middleware, agent-execution wrapper. |
| `backend/app/core/exceptions.py` | Custom exception types + centralized handlers returning a consistent JSON envelope. |
| `backend/tests/conftest.py` | Shared test fixtures: sets a test API key before import, fakes the DB dependency, provides a `TestClient`. |
| `backend/tests/test_health.py` | Health endpoint + request-id header. |
| `backend/tests/test_job_validation.py` | Job title/description length validation + 404 envelope. |
| `backend/tests/test_upload_validation.py` | Resume type/size/job-existence validation. |
| `backend/tests/test_exception_handlers.py` | All exception handlers + envelope shape + no-leak checks. |
| `backend/tests/test_config_validation.py` | Startup configuration fail-fast. |
| `backend/tests/test_logging.py` | Logging setup idempotency + agent wrapper behavior. |

### Modified files
| File | Change |
|---|---|
| `backend/app/main.py` | Calls `setup_logging()` then `settings.assert_valid()` at startup; registers `RequestLoggingMiddleware` and exception handlers; `/health` now returns `{"status": "healthy"}`. |
| `backend/app/core/config.py` | Added `log_level`, `sql_echo` settings and `assert_valid()` (fail-fast on missing `DATABASE_URL` / provider key). |
| `backend/app/core/database.py` | Engine honors `sql_echo` for optional DB-operation logging. |
| `backend/app/schemas/api.py` | `JobCreate` now validates title (2–200), description (10–5000), `required_skills` (≤50), `min_years` (0–80), and rejects blank title/description. |
| `backend/app/api/candidates.py` | File-type allow-list (PDF/DOCX), **streaming size check** (rejects before fully buffering), domain exceptions, logging. |
| `backend/app/api/jobs.py` | Uses `ResourceNotFoundError`; logs creation. |
| `backend/app/api/evaluations.py` | Uses `ResourceNotFoundError`; removed unused import. |
| `backend/app/agents/orchestrator.py` | Wraps every node with `log_agent(...)`; logs pipeline start/end. |
| `backend/app/services/pipeline_service.py` | DB-operation/lifecycle logging; stores a **generic** error message instead of the raw exception. |
| `backend/.env.example` | Documents `LOG_LEVEL` and `SQL_ECHO`. |

---

## 2. What was implemented & why

### 1) Structured logging (`app/core/logging.py`)
- **`setup_logging(level, sql_echo)`** — one idempotent function configures the root logger (stdout, timestamped format) and tames the noisy `sqlalchemy.engine` logger. Plain stdlib `logging`, no new dependencies (per "avoid overengineering").
- **`RequestLoggingMiddleware`** — logs `method path [request-id]` on the way in and `status duration` on the way out; assigns/propagates an `X-Request-ID` header. 5xx responses log at WARNING.
- **`log_agent(node_name)`** — a decorator wrapping each LangGraph node; logs start, success, *reported* errors (the agents' own `errors` list), and crashes — **without changing the node `state -> dict` contract.** Applied centrally in the orchestrator so no agent file had to change.
- **Agent execution logging** is wired in `orchestrator._build_graph()`; **DB operation logging** is covered two ways: explicit lifecycle logs in `pipeline_service` (status transitions, persistence outcome) and optional SQL echo via `SQL_ECHO=true`.
- **Error logging** is everywhere via `logger.exception(...)` in the handlers, middleware, agent wrapper, and pipeline service.

### 2) Startup validation (`config.assert_valid()` + `main.py`)
- Validates `DATABASE_URL` is set and **at least one** of `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` is present.
- Raises `ConfigurationError` → the app **refuses to start** (the call is at module import in `main.py`, before the server accepts traffic). Previously the app booted fine and every evaluation failed later at runtime.
- A non-fatal warning fires if the *selected* provider's key is empty but the other is set.

### 3) Global exception handling (`app/core/exceptions.py`)
Every error now returns:
```json
{ "success": false, "error": "<machine_code>", "message": "<human text>" }
```
Handlers registered (matched by exception type, including subclasses via MRO):
| Exception | Status | `error` code |
|---|---|---|
| `AppError` (+ subclasses: not_found, file_*, llm_error, configuration_error) | per-exception | per-exception |
| `RequestValidationError` (Pydantic/FastAPI) | 422 | `validation_error` |
| `SQLAlchemyError` | 500 | `database_error` |
| `StarletteHTTPException` | passthrough | mapped code |
| `Exception` (catch-all) | 500 | `internal_error` |
- **Security improvement:** raw DB/LLM/exception text is **logged, never returned** (the audit flagged `str(e)` leaking to clients). Validation messages are summarized into one readable string.

### 4) Request validation
- **Resume upload:** allow-list `{.pdf, .docx}` only (415 otherwise); size enforced by reading in 1 MiB chunks and aborting at the limit (413) — fixes the read-everything-then-check memory-DoS noted in the audit; empty extraction → 422.
- **Job:** title 2–200 chars, description 10–5000 chars, blank-rejection, bounded skills count and `min_years`.

### 5) Health endpoint
- `GET /health` → `{"status": "healthy"}` (was `{"status": "ok"}`).

### 6) Tests
- 24 tests across 6 files covering: health + request-id header; job validation (blank/short/long title, short/long description, negative years, 404 envelope); upload validation (unsupported type, missing file, oversized, valid-type-but-job-missing); all exception handlers + envelope shape + no-leak assertions; startup validation (valid anthropic-only, valid openai-only, missing keys, missing DB, lists-all); logging (idempotency, agent pass-through, error warning, crash re-raise).

---

## 3. Architectural decisions

1. **Centralize agent logging in the orchestrator, not in each agent.** Wrapping nodes with `log_agent(...)` at graph-build time gives uniform per-agent logging while touching exactly one file and preserving the `state -> dict` node contract (and the existing tests that monkeypatch `structured_llm`).

2. **Two exception layers: domain `AppError` vs. framework errors.** Endpoints raise typed domain exceptions (`ResourceNotFoundError`, `UnsupportedFileTypeError`, …) carrying their own status + code; handlers translate them. This replaces ad-hoc `HTTPException(404, "...")` and yields a single, consistent envelope. Subclass matching via Starlette's MRO lookup means one `AppError` handler covers the whole hierarchy.

3. **Fail fast at import time.** `assert_valid()` runs in `main.py` at import so a misconfigured deploy dies immediately with a clear message rather than serving 500s. Tests exercise `assert_valid()` directly on fresh `Settings(...)` instances to avoid coupling to process env.

4. **Stream uploads instead of buffering.** The size limit is enforced incrementally (chunked read) so an oversized file is rejected before it can exhaust memory — closing the specific DoS vector from the audit, and validating type *before* any DB work.

5. **Don't leak internals.** Handlers and the pipeline service log full detail server-side but return generic messages for 5xx/DB/unexpected errors; `Evaluation.error` now stores a generic string.

6. **No new dependencies / no overengineering.** Stdlib `logging` only; no JSON-log library, no APM. `SQL_ECHO` reuses SQLAlchemy's built-in echo rather than custom event listeners.

---

## 4. Verification

- **Static review only:** this environment has **no Python interpreter installed**, so `pytest` could not be run here. The tests are written against the standard `pytest` + `fastapi.testclient` stack already in `requirements.txt` (`pytest`, `httpx`).
- **To run:**
  ```bash
  cd backend
  pip install -r requirements.txt
  pytest -q
  ```
  `conftest.py` sets a dummy `ANTHROPIC_API_KEY` before import and overrides the DB dependency with an in-memory fake, so the suite needs **no Postgres, no network, and no real API key** — consistent with the existing `test_pipeline.py` approach.
- **Backward compatibility:** the existing `test_pipeline.py` is unaffected — node wrapping preserves behavior and the monkeypatched `structured_llm` is still resolved at call time.

## 5. Not in scope (deferred to later phases)
Authentication/authorization, rate limiting, durable job queue + `processing` reaper, Alembic migrations, prompt-injection mitigation, pagination, and the production frontend build remain open (see `FINAL_SCORECARD.md` Top 20). This phase deliberately covers only items 1–6 of the Phase 1 request.
