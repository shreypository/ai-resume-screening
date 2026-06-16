# TEST COVERAGE AUDIT

**Scope:** `backend/tests` (and absence of tests elsewhere)
**Date:** 2026-06-15
**Verdict:** A single, well-written test file covers the **agent graph wiring and the deterministic scorer** — the cleverest part of the system — using fake LLMs (no network/key needed). That is genuinely valuable. But it is the **only** test in the entire repo: no API tests, no persistence tests, no extractor tests, no validation/error-path tests, no frontend tests. Effective coverage of the production-critical paths (HTTP, DB, file handling, failure handling) is **near zero**.

---

## What exists (`tests/test_pipeline.py`) — GOOD quality, narrow scope

Three tests, all using a `_fake()` helper that swaps `structured_llm` for a `RunnableLambda` returning canned Pydantic objects:

1. `test_score_weights_sum_to_one` — guards the rubric weights sum to 1.0. ✅
2. `test_scorer_weighting_is_deterministic` — asserts the Python weighting math (`80·.4 + 60·.3 + 100·.2 + 40·.1 == 74`). Exactly the right thing to lock down. ✅
3. `test_full_graph_runs_with_fakes` — rebuilds the graph with all five nodes faked and asserts end-to-end state (parsed name, overall score, recommendation, question count, empty errors). ✅

This proves the LangGraph wiring composes and the deterministic core is correct. The fake-LLM technique is clean and reusable.

---

## What is NOT tested (the dangerous gaps)

### API / HTTP layer — 0% (despite `httpx` + `python-multipart` being installed)
No `TestClient`/`httpx` tests exist for any endpoint:
- `POST /jobs` create + validation, `GET /jobs`, `GET /jobs/{id}` 404.
- `POST /jobs/{id}/candidates`: the **size-limit (413)**, **unsupported-type (400)**, **empty-text (422)**, **job-not-found (404)** branches — all untested. These are exactly the security-relevant branches (see SECURITY_AUDIT.md S4).
- `GET /jobs/{id}/evaluations` ranking/ordering (score DESC NULLS LAST), `GET /evaluations/{id}` 404 + shape.

### Persistence / service layer — 0%
`pipeline_service.run_evaluation` is the **most complex stateful code in the app** (status transitions pending→processing→completed/failed, JSONB persistence, candidate backfill, question replacement, rollback on exception) and has **no test**. Regressions here corrupt evaluation data silently.

### Resume extractor — 0%
`extract_text` PDF/DOCX/TXT branches and the `ValueError` on unsupported types are untested. No fixture files. The decode-errors path and empty-extraction path are untested.

### Individual agent failure handling — partial
The "happy path" graph is tested, but the **failure short-circuits** (parse returns `None` → match/score/etc. skip; the `errors` propagation) are **not** tested. The known `errors`-reducer overwrite bug (see AGENT_AUDIT.md) would not be caught by current tests.

### Schema / validation — 0%
Pydantic constraints (`ge=0, le=100`, enums) and the `JobCreate` defaults are untested.

### Database models / migrations — 0%
No test that the schema builds, that cascades work, or (critically) that Alembic migrations apply — there are no migrations to test (see DATABASE_AUDIT.md).

### Frontend — 0%
No vitest/RTL/Playwright. No test for the API client, polling logic, or rendering. The polling-never-stops bug (FRONTEND_AUDIT.md) is exactly the kind of thing a test would catch.

### Non-functional — 0%
No load test, no concurrency test on background tasks, no prompt-injection regression test.

---

## Tooling gaps
- No `pytest.ini`/`conftest.py` — tests assume CWD is `backend/`. No coverage measurement (`pytest-cov` not in requirements). No CI to run any of it.
- No test database fixture (SQLite/Postgres-testcontainer) — which is *why* persistence is untested (it needs a DB).

---

## Critical missing tests (priority order)
1. **`upload_resume` branch tests** (413/400/422/404) — security-adjacent, easy with `TestClient`.
2. **`run_evaluation` persistence test** with a fake graph + test DB (SQLite or testcontainer) — covers the riskiest stateful code, including the `failed` path and rollback.
3. **`extract_text`** unit tests with small PDF/DOCX/TXT fixtures + unsupported-type error.
4. **Agent failure-path tests** (parse fails → downstream skips, error captured) — would surface the `errors` reducer bug.
5. **API ranking-order test** (score DESC NULLS LAST, created_at tiebreak).
6. Add `pytest-cov` + a CI workflow gating PRs; add at least smoke frontend tests.

**Estimated current meaningful coverage of production-critical code: ~10–15%** (agent wiring well-covered; everything stateful/HTTP/IO essentially uncovered).
