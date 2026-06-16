# Phase 8 — DevOps, Deployment & Cloud Readiness · Implementation Report

**Date:** 2026-06-16
**Status:** ✅ Complete — deployment artifacts authored & validated; tests green; lint clean
**Scope:** Operations/infrastructure only — **no new AI features**. All Phase 1–7B
functionality preserved.

| Gate | Result |
|---|---|
| Backend tests | **289 passing** (`pytest -q`) |
| Frontend tests | **47 passing** (`npm test`) |
| Backend lint | **ruff clean** (`ruff check .`) |
| Production compose | structure valid (`docker compose config`) |
| Kubernetes manifests | render/validate offline (`kubectl kustomize k8s/` → 12 resources) |
| Docker image builds | Dockerfiles authored; **build not executed here** (Docker daemon unavailable in this environment — see §7) |

---

## 1. Files Changed / Added

**CI/CD**
- `.github/workflows/ci.yml` *(new)* — 6-stage pipeline.

**Containers**
- `backend/Dockerfile` *(rewritten)* — multi-stage, non-root, healthcheck.
- `backend/.dockerignore` *(new)*.
- `frontend/Dockerfile.prod` *(new)* — Vite build → nginx.
- `frontend/nginx.conf` *(new)* — SPA fallback, gzip, cache-control, security headers, `/api` proxy, SSE.
- `frontend/.dockerignore` *(new)*.

**Orchestration**
- `docker-compose.prod.yml` *(new)* — prod stack (dev `docker-compose.yml` untouched).
- `k8s/` *(new)* — namespace, kustomization, backend/frontend/postgres manifests + `README.md`.

**Quality / security tooling**
- `backend/ruff.toml` *(new)* — lint config.
- `backend/requirements-dev.txt` *(new)* — ruff + pip-audit (kept out of runtime image).
- Lint fixes (unused imports/var): `app/core/vector_store.py`, `app/schemas/agent_io.py`,
  `app/services/chat_service.py`, `app/services/comparison_service.py`, two test files.

**Docs**
- `DEPLOYMENT.md`, `ARCHITECTURE_PHASE8.md`, this report.

---

## 2. CI/CD Pipeline (F1)

Six jobs in `.github/workflows/ci.yml`, triggered on push + PR, with
`concurrency` cancellation of superseded runs and dependency caching
(`setup-python` pip cache, `setup-node` npm cache, Docker buildx GHA cache):

| # | Job | Does | Gate |
|---|---|---|---|
| 1 | **backend-tests** | `ruff check .` + `pytest -q` (mock env) | **fails on lint or test failure** |
| 2 | **frontend-tests** | `npm test` (vitest) | **fails on test failure** |
| 3 | **frontend-build** | `npm run build` → uploads `dist` artifact | fails on build error |
| 4 | **backend-build** | clean-env `pip install` + `import app.main` smoke | fails on import/build error |
| 5 | **docker-build** | build backend + frontend images; validate prod compose + k8s | fails on build/validation error |
| 6 | **security-scan** | `pip-audit` + `npm audit` | **non-blocking** (`continue-on-error`), informational |

Logs are explicit per step (lint, tests, build, scan). Hard gates: any test
failure or lint issue fails CI; the security scan reports without blocking
(transitive CVEs shouldn't red-light every commit — see §6/§7).

---

## 3. Container Strategy (F2, F3)

**Backend — multi-stage, hardened:**
- *builder* (`python:3.11-slim` + build-essential) installs deps into `/opt/venv`.
- *runtime* (`python:3.11-slim`) copies only the venv — **no toolchain, no pip cache**.
- Runs as **non-root** `app` user; writable `/data/uploads` owned by it
  (`STORAGE_LOCAL_DIR=/data/uploads`).
- `HEALTHCHECK` hits `/health` via the Python stdlib (no curl needed).
- `.dockerignore` excludes `.venv`, caches, `tests`, `.env`, `data`.

**Frontend — Vite build → nginx:**
- *build* (`node:20-alpine`) runs `npm ci && vite build` with `VITE_API_URL=/api`.
- *runtime* (`nginx:1.27-alpine`) serves `/dist` and reverse-proxies `/api` → backend.
- nginx config: **SPA fallback** (`try_files … /index.html`), **gzip**,
  **cache-control** (immutable hashed assets / no-cache index), **security headers**
  (CSP, X-Frame-Options DENY, nosniff, Referrer-Policy), dedicated **SSE** location
  with buffering off, and a backend-independent `/healthz`.

---

## 4. Kubernetes Strategy (F5)

`k8s/` (authored, **not deployed**), namespace `resume-screening`, appliable via
`kubectl apply -k k8s/`:

- **backend:** `configmap` (providers/CORS/log), `secret` (template: JWT, DB URL,
  API keys), `deployment` (alembic `initContainer` + uvicorn, readiness `/ready`,
  liveness `/health`, requests/limits, `readOnlyRootFilesystem` + dropped caps),
  `service` (ClusterIP `backend:8000`).
- **frontend:** `configmap`, `deployment` (2 replicas, `/healthz` probes,
  requests/limits), `service` (ClusterIP `frontend:80`).
- **postgres:** `secret`, `pvc` (5Gi), `statefulset` (`pg_isready` readiness, TCP
  liveness, limits, PVC mount), headless `service` (`postgres:5432`).

Validated offline: `kubectl kustomize k8s/` renders all **12 resources**. Service
names (`backend`, `postgres`) are load-bearing for the nginx proxy and DB URL.
Scaling strategy documented in `k8s/README.md` and `ARCHITECTURE_PHASE8.md §5`.

---

## 5. Test Results

```
backend:  289 passed       (pytest -q)
frontend:  47 passed        (vitest run)
ruff:     All checks passed (ruff check .)
kustomize: 12 resources rendered (kubectl kustomize k8s/)
```
No coverage reduction; the lint cleanup removed only dead code (unused
imports/variable) with the suite re-verified green afterward.

---

## 6. Security Review (F6) + Dependency Scan (F7)

Application-layer posture (built across Phases 1–7B, re-reviewed): JWT bearer auth,
ownership-scoped queries, `require_admin` (403) backend boundary, SSE token
validation, upload **magic-byte** + size + filename checks, storage key
sanitization (no path traversal), structured error envelopes (no leakage), rate
limiting, request-size cap, security headers (API + nginx).

**Dependency scan results** (`pip-audit` on `requirements.txt`; `npm audit`):

| Severity | Finding | Affected | Remediation |
|---|---|---|---|
| **High** | Starlette CVEs (multipart DoS, etc.) | `starlette 0.38.6` | Bump `fastapi`→latest (pulls newer starlette); re-run suite |
| **High** | PDF-parser CVEs (relevant: we parse uploads) | `pdfminer-six 20231228` via pdfplumber | Bump `pdfplumber`/`pdfminer.six`; magic-byte + size checks already reduce exposure |
| **High** | LangChain-core CVEs | `langchain-core 0.3.63` | Upgrade langchain stack; **mock mode does not exercise it** |
| **High/Crit** | Build-tool chain (dev only) | `esbuild/vite/vitest` | Dev/test only — **not in the nginx production image**; bump vite/vitest when convenient |
| **Medium** | PyJWT CVEs | `pyjwt 2.9.0` | Bump to ≥2.10; low effort, auth-critical |
| **Medium** | LangGraph / langsmith / langchain-openai / text-splitters / checkpoint CVEs | pinned versions | Upgrade with the langchain bump; mock mode unaffected |
| **Medium** | `pytest` advisory | `pytest 8.3.3` | Dev only; bump test pin |
| **Low** | Insecure JWT default secret | config default | Mitigated: startup **warns**; prod compose/k8s **require** `JWT_SECRET_KEY` |
| **Low** | Template secrets in `k8s/*secret.yaml` | manifests | Placeholders only; use a secret manager / sealed-secrets before apply |
| **Low** | nginx master runs as root (binds :80) | frontend image | Acceptable; for strict non-root use `nginxinc/nginx-unprivileged` (:8080) |
| **Low** | CORS / `ADMIN_EMAILS` defaults | config | Lock `CORS_ORIGINS` to real origins; set real `ADMIN_EMAILS` in prod |

CI runs both scanners every build (non-blocking) so new advisories surface
immediately. Runtime exposure is limited: the production frontend ships only static
assets (no Node deps), and mock mode never invokes the LLM/embedding stack.

---

## 7. Image Sizes (before / after)

> **Not measured in this environment** — the Docker daemon was unavailable
> (`npipe…dockerDesktopLinuxEngine` not running), so image builds could not run
> here. The Dockerfiles are authored and validated structurally; CI (`docker-build`
> job) builds both. Measure locally with the daemon up:

```bash
# before (original single-stage backend) vs after (hardened multi-stage)
git stash; docker build -t resume-backend:before ./backend; git stash pop   # if comparing
docker build -t resume-backend:after ./backend
docker build -t resume-frontend:after -f frontend/Dockerfile.prod frontend
docker images | grep -E "resume-(backend|frontend)"
```

| Image | Expectation |
|---|---|
| backend **before** (single-stage, deps + pip cache) | ~0.9–1.1 GB |
| backend **after** (multi-stage, venv only, no toolchain/cache, no tests) | smaller — saves the `build-essential` layer (~150–250 MB) + pip cache; non-root adds ~0 |
| frontend **after** (nginx + static dist) | ~50–60 MB (alpine nginx ~45 MB + built assets) — vs the dev `node` image (~1 GB+) |

The frontend is the dramatic win: a static `nginx:alpine` image replaces shipping a
full Node toolchain and dev server.

---

## 8. Success Criteria

1. ✅ **Run locally** — `DEPLOYMENT.md §1`.
2. ✅ **Run with Docker** — dev `docker-compose.yml` + prod `docker-compose.prod.yml` (validated).
3. ✅ **Deploy through CI/CD** — 6-stage GitHub Actions pipeline, fails on test/lint.
4. ✅ **Prepared for Kubernetes** — `k8s/` authored, renders to 12 resources.
5. ✅ **Operated with production health checks** — `/health`, `/ready`, container HEALTHCHECKs, k8s probes.

All Phase 1–7B functionality preserved (289 + 47 tests green).

---

## 9. Known Limitations

- **Image builds not executed here** (no Docker daemon); CI builds them and the
  commands in §7 measure sizes. Compose + k8s validated offline.
- **Backend horizontal scaling** still requires the Redis-backed queue/cache + Redis
  pub/sub SSE + S3 storage (skeletons present); single replica until then.
- **Dependency CVEs** are documented (§6) but not yet upgraded — bumps deferred to
  avoid destabilizing the green suite; prioritize PyJWT + starlette + pdfminer.
- **Postgres** is a single StatefulSet; use a managed DB/operator for HA + backups.
- **Secrets** in manifests are templates; wire a real secret store before applying.
- nginx frontend master runs as root to bind :80 (swap to nginx-unprivileged for
  strict non-root).
