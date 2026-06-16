# Deployment Guide

Four ways to run the AI Resume Screening platform, from a laptop to Kubernetes.
Everything works **offline** in mock mode (`LLM_PROVIDER=mock`,
`EMBEDDING_PROVIDER=mock`) with zero external AI services.

| Target | Use case | Section |
|---|---|---|
| Local (no containers) | Development, fastest iteration | [1](#1-local-deployment) |
| Docker (dev compose) | Local full stack incl. Postgres | [2](#2-docker-deployment-dev) |
| Docker (prod compose) | Production-shaped single host | [3](#3-production-deployment-docker) |
| Kubernetes | Cloud / cluster (manifests authored, not applied) | [4](#4-kubernetes-deployment) |

---

## 1. Local Deployment

**Prerequisites:** Python 3.11+, Node 20+, a running PostgreSQL (or use the dev
compose `db` service just for Postgres).

### Backend
```bash
cd backend
python -m venv .venv && . .venv/Scripts/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# minimal env (mock mode):
export LLM_PROVIDER=mock EMBEDDING_PROVIDER=mock
export JWT_SECRET_KEY="dev-secret-change-me"
export DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/recruiter"
alembic upgrade head            # create schema
uvicorn app.main:app --reload   # http://localhost:8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev                     # http://localhost:5173 (proxies to :8000 via VITE_API_URL)
```

### Tests
```bash
cd backend && pytest -q         # 289 passing
cd frontend && npm test         # 47 passing
```

---

## 2. Docker Deployment (dev)

The original `docker-compose.yml` is for development (Vite dev server + hot reload).

```bash
docker compose up --build
# frontend  -> http://localhost:5173
# backend   -> http://localhost:8000
# postgres  -> localhost:5432
```

Stop and wipe: `docker compose down -v`.

---

## 3. Production Deployment (Docker)

`docker-compose.prod.yml` runs the hardened backend (multi-stage, non-root,
migrations on start) and the nginx static frontend (Vite build served + `/api`
reverse-proxied to the backend). Only the frontend port is published.

### 3.1 Configure
Create a `.env` next to the compose file:
```dotenv
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<strong-password>
POSTGRES_DB=recruiter
JWT_SECRET_KEY=<long-random-string>          # REQUIRED; no insecure default
LLM_PROVIDER=mock
EMBEDDING_PROVIDER=mock
# ANTHROPIC_API_KEY=...   # only if LLM_PROVIDER=anthropic
CORS_ORIGINS=["http://localhost:8080"]
ADMIN_EMAILS=["admin@example.com"]            # who becomes admin on login
FRONTEND_PORT=8080
```
Generate a secret: `python -c "import secrets;print(secrets.token_urlsafe(48))"`.

### 3.2 Launch
```bash
docker compose -f docker-compose.prod.yml config      # validate
docker compose -f docker-compose.prod.yml up -d --build
# app -> http://localhost:8080   (nginx serves SPA + proxies /api -> backend)
```

### 3.3 Operate
```bash
docker compose -f docker-compose.prod.yml ps          # health status
curl localhost:8080/healthz                            # frontend liveness
docker compose -f docker-compose.prod.yml exec backend \
  python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/ready').read())"
docker compose -f docker-compose.prod.yml logs -f backend
docker compose -f docker-compose.prod.yml down         # stop (keep data volume)
```

The first admin: register/login with an email listed in `ADMIN_EMAILS`; the
"⚙ Admin Console" nav appears and `/admin` unlocks.

---

## 4. Kubernetes Deployment

Manifests live in `k8s/` (**authored for review, not auto-applied**). See
[`k8s/README.md`](k8s/README.md) for layout and the scaling strategy.

### 4.1 Build & push images
```bash
docker build -t <registry>/resume-backend:1.0 ./backend
docker build -t <registry>/resume-frontend:1.0 -f ./frontend/Dockerfile.prod ./frontend
docker push <registry>/resume-backend:1.0
docker push <registry>/resume-frontend:1.0
# then set those image refs in k8s/backend/deployment.yaml & k8s/frontend/deployment.yaml
```

### 4.2 Configure secrets
Edit the **template** secrets before applying:
- `k8s/backend/secret.yaml` → `JWT_SECRET_KEY`, `DATABASE_URL`, API keys.
- `k8s/postgres/secret.yaml` → `POSTGRES_PASSWORD` (keep in sync with `DATABASE_URL`).

(In a real cluster, use Sealed Secrets / External Secrets / a cloud secret store
instead of committing these.)

### 4.3 Validate & apply
```bash
kubectl kustomize k8s/                 # render/validate offline
kubectl apply -k k8s/                  # create namespace + all resources
kubectl -n resume-screening get pods,svc,pvc
kubectl -n resume-screening rollout status deploy/backend
kubectl -n resume-screening port-forward svc/frontend 8080:80   # browse locally
```

Probes: backend readiness `/ready` (503 until DB/storage/queue/vector are up),
backend liveness `/health`, frontend `/healthz`, postgres `pg_isready`.

### 4.4 Scaling
Frontend scales out today. The backend is single-replica until the Redis-backed
queue/cache + Redis pub/sub SSE + S3 storage are enabled — see
[`k8s/README.md`](k8s/README.md#scaling-strategy).

---

## Environment Variables (reference)

| Var | Default | Notes |
|---|---|---|
| `DATABASE_URL` | local postgres | required |
| `JWT_SECRET_KEY` | dev default (warns) | **set in prod** |
| `LLM_PROVIDER` / `EMBEDDING_PROVIDER` | `anthropic` / `mock` | use `mock` for offline |
| `STORAGE_PROVIDER` | `local` | `s3` / `r2` skeletons available |
| `QUEUE_PROVIDER` | `memory` | `redis` skeleton available |
| `CACHE_PROVIDER` | `memory` | `redis` skeleton available |
| `QUEUE_WORKER_ENABLED` | `true` | `false` in tests |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | JSON list |
| `ADMIN_EMAILS` | `[]` | JSON list; grants admin on login |
| `MAX_UPLOAD_MB` | `10` | resume size cap |

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Backend container restarts | `/ready` failing — check `DATABASE_URL` and that Postgres is healthy |
| `app refuses to start` | Missing `JWT_SECRET_KEY` or DB URL; see startup `ConfigurationError` |
| SPA loads but API 404/blocked | nginx upstream `backend` unreachable; ensure the backend Service/container is named `backend` |
| SSE not updating live | proxy buffering — the `/api/events/` location sets `proxy_buffering off`; check intermediaries |
| Uploads rejected | wrong type/size or magic-byte mismatch (PDF/DOCX only) |
