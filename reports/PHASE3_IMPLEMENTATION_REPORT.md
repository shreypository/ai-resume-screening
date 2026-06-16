# Phase 3 — Authentication & Security Hardening: Implementation Report

**Date:** 2026-06-15
**Engineer:** Senior Security Engineer / Backend Engineer
**Scope:** Backend only.
**Status:** ✅ Complete. **73/73 tests pass.** Migrations compile to valid Postgres DDL (offline render verified). This phase closes the two **blocker** findings from the audit (no authN, no authZ/IDOR) plus rate limiting, security headers, request-size limits, and a prompt-injection defense layer.

This raises the Security posture from the audit's **2/10** toward production-acceptable: every data endpoint now requires a valid JWT and is scoped to its owner.

---

## 1. Files changed

### New files
| File | Purpose |
|---|---|
| `backend/app/core/security.py` | bcrypt password hashing + PyJWT access tokens (pure, unit-testable). |
| `backend/app/core/auth.py` | `get_current_user` dependency (Bearer JWT → active `User`). |
| `backend/app/core/middleware.py` | `SecurityHeadersMiddleware`, `RateLimitMiddleware`, `RequestSizeLimitMiddleware`. |
| `backend/app/core/prompt_guard.py` | Lightweight prompt-injection detection + redaction. |
| `backend/app/api/auth.py` | `POST /auth/register`, `POST /auth/login`. |
| `backend/app/schemas/auth.py` | `UserRegister`, `UserLogin`, `UserOut`, `TokenOut`. |
| `backend/alembic/versions/0002_users_and_ownership.py` | `users` table + `jobs.owner_id` FK. |
| `backend/tests/test_auth.py` | Registration, login, JWT (13 tests). |
| `backend/tests/test_authorization.py` | AuthN required + ownership/IDOR (8 tests). |
| `backend/tests/test_prompt_guard.py` | Injection detection/sanitization (6 tests). |
| `backend/tests/test_security.py` | Headers, rate limit, size limit (6 tests). |

### Modified files
| File | Change |
|---|---|
| `backend/app/models/db_models.py` | New `User` model; `Job.owner_id` FK + `owner` relationship. |
| `backend/app/core/config.py` | JWT, rate-limit, request-size settings; warn on default JWT secret. |
| `backend/app/core/exceptions.py` | `AuthenticationError` (401), `AuthorizationError` (403), `ConflictError` (409). |
| `backend/app/api/jobs.py` | Require auth; set `owner_id`; scope list; 404 on non-owned. |
| `backend/app/api/candidates.py` | Require auth; verify job ownership before upload. |
| `backend/app/api/evaluations.py` | Require auth; verify job ownership (list + detail). |
| `backend/app/agents/parser_agent.py` | Sanitize resume text + delimit it as untrusted data before the LLM. |
| `backend/app/main.py` | Register auth router; add security middleware stack; CORS hardening. |
| `backend/requirements.txt` | `PyJWT==2.9.0`, `bcrypt==4.2.0`. |
| `backend/.env.example` | JWT + security settings documented. |
| `backend/tests/conftest.py` | Auth-aware fixtures (`client`, `auth_client`), richer fake session. |
| `backend/tests/test_migrations.py` | Head is now `0002`; assert users/ownership DDL. |

---

## 2. Security decisions

### Authentication
- **bcrypt** for password hashing (`bcrypt==4.2.0`, cost 12 via `gensalt()`); inputs truncated to bcrypt's 72-byte limit for well-defined behavior. Hashes are never returned by the API.
- **JWT (HS256)** access tokens via `PyJWT`, with `iat`/`exp` claims and a configurable expiry (`ACCESS_TOKEN_EXPIRE_MINUTES`, default 60). The user id is the `sub`.
- **Chose PyJWT + bcrypt directly** over `python-jose`/`passlib` — fewer transitive deps, both actively maintained, no deprecation warnings.
- **Generic auth errors** — login returns one "Invalid email or password" regardless of whether the user exists or the password was wrong (no user-enumeration). Failed logins are logged.
- **JWT secret hygiene** — `assert_valid()` warns loudly when the insecure development default is in use; `.env.example` instructs `openssl rand -hex 32`.

### Authorization (anti-IDOR)
- Every job belongs to a `User` via `Job.owner_id` (NOT NULL FK, `ON DELETE CASCADE`).
- `/jobs`, `/jobs/{id}/candidates`, `/jobs/{id}/evaluations`, `/evaluations/{id}` all require `Depends(get_current_user)`.
- **List endpoints are owner-scoped** (`WHERE owner_id = current_user.id`).
- **Object endpoints return `404` (not `403`) for resources that exist but aren't owned** — this prevents IDOR *and* avoids disclosing that an id exists. Evaluations are checked through their parent job's `owner_id`.
- `get_current_user` rejects missing/invalid/expired tokens and **inactive users** (`is_active=False`).

### Transport / network hardening
- **Security headers** on every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `X-XSS-Protection: 0`, a restrictive `Content-Security-Policy` (`default-src 'none'; frame-ancestors 'none'` — this is a JSON API, not HTML), and `Strict-Transport-Security`.
- **Rate limiting** — in-memory fixed-window per client IP. General default **300/min**; **/auth stricter at 20/min** to blunt credential brute-forcing. Returns the standard `429` error envelope. *Per-process* (documented); a multi-worker deployment should back this with Redis.
- **Request size limit** — a `Content-Length` guard rejects bodies over `MAX_REQUEST_MB` (default 12) with `413`, complementing the Phase-1 streaming per-file upload cap.
- **CORS reviewed & tightened** — explicit origins retained; `allow_credentials` set to **False** (bearer tokens use the `Authorization` header, not cookies, so the dangerous "credentials + wildcard" combination is structurally impossible); methods limited to `GET/POST/OPTIONS`; headers to `Authorization, Content-Type`.

### Prompt-injection defense (lightweight, by design)
- `app/core/prompt_guard.py` scans resume text with ~10 high-signal regexes (e.g. "ignore previous instructions", "system prompt", "you are now…", chat-role markers, special tokens), **redacts** matches with `[redacted]`, and **logs a truncated snippet** for review.
- The **parser agent** sanitizes text *before* it reaches the LLM and wraps it in `<resume>…</resume>` delimiters with a system instruction to treat the contents strictly as data. This is defense-in-depth, not a guarantee — kept deliberately small per the brief.

### Error envelope consistency
- New exceptions reuse the Phase-1 `AppError` handler, so auth/authz failures return the same `{"success": false, "error": "...", "message": "..."}` shape (`unauthorized`, `forbidden`, `conflict`, `not_found`, `rate_limited`, `request_too_large`).

---

## 3. Data model & migration

```sql
-- 0002_users_and_ownership (offline render, verified)
CREATE TABLE users (
    id UUID NOT NULL, email VARCHAR(320) NOT NULL, hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(200) NOT NULL, is_active BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, PRIMARY KEY (id));
CREATE UNIQUE INDEX ix_users_email ON users (email);
ALTER TABLE jobs ADD COLUMN owner_id UUID NOT NULL;
CREATE INDEX ix_jobs_owner_id ON jobs (owner_id);
ALTER TABLE jobs ADD CONSTRAINT fk_jobs_owner_id_users
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE;
```

- `email` is **unique** (enforced by a unique index) and indexed for login lookups.
- `owner_id` is **NOT NULL** — assumes a greenfield deploy (no jobs to backfill). The migration docstring documents the populated-DB path (add nullable → backfill → set NOT NULL).
- Migration chain: `0001_initial → 0002_users_and_ownership`; single head verified.

---

## 4. Test results

**Verification commands:**
```
cd backend && python -m pytest          # 73 passed
alembic upgrade head --sql              # (offline) renders users + ownership DDL — verified
```

**Full suite:**
```
tests\test_auth.py .............                  [13]
tests\test_authorization.py ........             [ 8]
tests\test_config_validation.py .....            [ 5]
tests\test_exception_handlers.py ....            [ 4]
tests\test_health.py ....                        [ 4]
tests\test_job_validation.py .......             [ 7]
tests\test_logging.py ....                       [ 4]
tests\test_migrations.py .....                   [ 5]
tests\test_pipeline.py ...                       [ 3]
tests\test_prompt_guard.py ......                [ 6]
tests\test_security.py ......                    [ 6]
tests\test_transactions.py ....                  [ 4]
tests\test_upload_validation.py ....             [ 4]
============================= 73 passed in 3.72s =============================
```

**New coverage added in Phase 3 (33 tests):**
- **Registration:** success, short password (422), bad email (422), duplicate email (409).
- **Login:** success + token decode, wrong password (401), unknown user (401), inactive account (401).
- **JWT:** hash/verify round-trip, bad-hash safety, token round-trip, expired rejected, tampered rejected.
- **Authorization:** auth required (401), invalid token (401), inactive user (401), owner can read own job/evaluation, **IDOR on job → 404**, **IDOR on evaluation → 404**, cannot upload to another user's job (404).
- **Prompt injection:** single/multiple pattern detection, redaction, clean text untouched, empty input, **parser redacts before the LLM**.
- **Security middleware:** headers present (integration + unit), rate-limit blocks after threshold (429) and passes when disabled, request-size limit rejects large (413) / allows small.

- ✅ **All tests pass (73/73).**
- ✅ **Migration compiles** (offline DDL verified for both revisions).
- ✅ **Auth + ownership enforced**; IDOR returns 404.

> Testing note: as in Phases 1–2, no live Postgres is provisioned, so DB-backed flows use an in-memory fake `Session` (with id/timestamp assignment and unique-email enforcement) and migrations are validated via offline SQL rendering. JWT, hashing, prompt-guard, and middleware logic are tested directly with no fakes.

---

## 5. Follow-ups / not in scope
- **Frontend is unchanged** and does not yet send the `Authorization` header — it must be updated (login screen + token storage + attach bearer) before the UI works end-to-end against the now-protected API.
- Refresh tokens / token revocation / logout, password reset, email verification.
- Move rate-limit + token denylist state to **Redis** for multi-worker deployments.
- Per-user quotas on uploads (cost control), and audit logging of access to candidate PII.
- Remaining audit items: durable job queue + `processing` reaper, PII retention policy (see `FINAL_SCORECARD.md`).
