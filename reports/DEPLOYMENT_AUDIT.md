# DEPLOYMENT AUDIT

**Scope:** `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, runtime config
**Date:** 2026-06-15
**Verdict:** The Compose stack will **build and boot for local development**, and the DB health-gating is done correctly. But it is **not production-ready**: the frontend ships the **Vite dev server** (not a built/served bundle), the backend uses `create_all` instead of migrations, there is **no `.dockerignore`** (secret-leak + bloat), a single uvicorn worker with in-process background tasks, and no restart policies, resource limits, or API healthcheck.

---

## Build success likelihood

| Image | Will it build? | Notes |
|---|---|---|
| `backend` | **Likely ✅** | `python:3.11-slim` + pinned `requirements.txt`. `pdfplumber` pulls heavy native deps but ships wheels for slim; `psycopg[binary]` is a wheel. No system build deps installed — should be fine with current pins. |
| `frontend` | **Likely ✅ (dev only)** | `node:20-slim`, `npm install` (no lockfile → non-reproducible), then `npm run dev`. Builds, but produces a **dev** container. |
| Compose up | **Likely ✅ for dev** | `db` healthcheck gates `api`; `api` runs `init_db` then uvicorn; `web` depends on `api`. |

## CRITICAL deployment issues

### D1. Frontend container runs the dev server 🔴
`frontend/Dockerfile` ends with `CMD ["npm", "run", "dev"]` and Compose exposes `5173`. This serves the **unoptimized Vite dev server** with HMR — never appropriate for production (no minification, source maps exposed, dev-only security posture, poor performance). There is **no `vite build` + static serve (nginx/caddy)** path anywhere. The `build`/`preview` scripts exist in `package.json` but are unused.

### D2. Schema via `create_all`, not migrations 🔴
Compose `api` command runs `python -m app.init_db` (`Base.metadata.create_all`). The README documents `alembic upgrade head` as the production path, but **there are no migrations** (empty `alembic/versions/`). `create_all` cannot evolve an existing schema — the first model change in prod has no path and no rollback. (See DATABASE_AUDIT.md.)

### D3. No `.dockerignore` → secret leak + bloat 🔴
Backend `COPY . .` will copy a local `backend/.env` (real API keys, if present) into the image, plus `__pycache__`/`.venv`/tests. Frontend `COPY . .` copies `node_modules`/`dist`. Secrets baked into image layers are a serious exposure (image registries, layer caching).

## HIGH issues

### D4. Single worker, non-durable background work
`uvicorn app.main:app` runs **one** process/worker. Resume screening runs as in-process `BackgroundTasks` on the threadpool. Consequences:
- Throughput is limited; long LLM pipelines tie up threadpool slots and degrade request latency.
- A restart/crash **loses in-flight evaluations**; rows stay `processing` forever (no reaper). Not horizontally scalable as-is. README acknowledges "swap for Celery" but nothing is in place.

### D5. No API healthcheck / restart policy
- `api` has a `/health` endpoint but **no Docker `healthcheck`**, so `web depends_on: [api]` only waits for the *container start*, not readiness.
- No `restart: unless-stopped` on any service → a crashed container stays down.
- No resource limits (`mem_limit`/CPU) → a runaway extraction (SECURITY_AUDIT.md S4/S6) can starve the host.

## Environment variables

- `api` loads `env_file: ./backend/.env` and **overrides `DATABASE_URL`** in `environment:` to point at the `db` service — correct precedence.
- **`backend/.env` must exist or `docker compose up` fails** (no fallback). Not documented as a hard requirement beyond the README copy step.
- `ANTHROPIC_API_KEY` has no startup validation — the stack boots green, then every evaluation fails (see BACKEND_AUDIT.md B3).
- `web` sets `VITE_API_URL=http://localhost:8000` at runtime. For the **dev server** this works (browser hits the published host port). For a **production build**, `import.meta.env.VITE_API_URL` is inlined at **build time**, so this runtime env would be ignored — another reason D1 must be fixed properly (pass it as a build arg).
- `CORS_ORIGINS` must be valid JSON in env (pydantic-settings) — undocumented footgun.

## Missing services / infra

- **No reverse proxy / TLS** (nginx/traefik/caddy). API and web are exposed directly on host ports; no HTTPS.
- **No durable job queue / worker** (Celery/RQ + Redis) despite the architecture depending on async work.
- **No object storage** — only the filename is stored, not the file (acknowledged in README).
- **No log aggregation / tracing / metrics** (no LangSmith, no Prometheus, no structured logs to ship).
- **No backups** for the `pgdata` volume.
- DB credentials are the hardcoded `postgres/postgres`.

## Production readiness summary

| Dimension | State |
|---|---|
| Local dev bring-up | ✅ Works |
| Reproducible builds | ⚠️ No lockfile, `npm install` not `ci` |
| Secrets hygiene | 🔴 No `.dockerignore`, hardcoded DB creds |
| Frontend prod artifact | 🔴 Dev server only |
| Schema management | 🔴 `create_all`, no migrations |
| Scalability / durability | 🔴 Single worker, in-proc tasks |
| Observability | 🔴 None |
| TLS / proxy / auth | 🔴 None |
| Resilience (restart/health/limits) | 🔴 None |

---

## Deployment priorities
1. **Multi-stage frontend build → nginx** serving static assets, with `VITE_API_URL` as a build arg (D1).
2. Add **`.dockerignore`** to both services (D3).
3. Switch deploy to **Alembic migrations**; create the initial revision (D2).
4. Run uvicorn behind **gunicorn with multiple workers** and move screening to a **durable queue/worker**; add a `processing` reaper (D4).
5. Add **API healthcheck, `restart` policy, resource limits**, and put everything behind a **TLS reverse proxy** (D5).
