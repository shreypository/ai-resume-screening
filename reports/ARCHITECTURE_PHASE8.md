# Architecture — Phase 8 (Deployment & Cloud Readiness)

Diagrams for the deployable system: application, deployment topologies, network
flow, container layout, and scaling. (For the app-internal design — abstractions,
SSE, admin — see `REPORT7.md`.)

---

## 1. Application Architecture

```
┌────────────────────────────── React SPA (nginx) ──────────────────────────────┐
│ AuthContext(isAdmin) · ProtectedRoute/AdminRoute · ToastContext                 │
│ Pages: Login/Register · Dashboard · JobView(live) · Search · Chat · Shortlists  │
│        · Admin(metrics/health/audit)                                            │
│ Realtime: useEventStream ──(EventSource /api/events/stream)                      │
└───────────────┬──────────────────────────────────────────────┬─────────────────┘
        REST /api/*                                       SSE /api/events/stream
                │                                                 │
┌───────────────▼─────────────────────────────────────────────────▼──────────────┐
│                                  FastAPI                                          │
│ Middleware: RequestLogging → CORS → SecurityHeaders → RateLimit → SizeLimit       │
│ Routers: auth · jobs · candidates · evaluations · comparison · analytics ·        │
│          skill_gap · chat · search · shortlists · meta(health/ready/metrics/sse) ·│
│          admin(metrics/audit/health)                                             │
│ Lifespan: register run_evaluation handler → start queue worker thread             │
│                                                                                   │
│ Agents (LangGraph): parser → matcher → scorer → interviewer → reporter            │
│ Cross-cutting: METRICS registry · EventBroker(SSE) · audit_service                │
│ Abstractions (vendor-neutral, env-switched):                                      │
│   StorageProvider · TaskQueue · CacheProvider · EmbeddingProvider · VectorStore   │
└───────┬───────────────┬──────────────┬───────────────┬───────────────────────────┘
        ▼               ▼              ▼               ▼
    Postgres        Local/S3        InMemory/        InMemory/      (mock|anthropic|
   (SQLAlchemy)     storage         Redis queue      Redis cache     openai LLM/embed)
```

---

## 2. Deployment Architecture

### 2a. Production Docker Compose (single host)
```
                       Host :8080
                          │
              ┌───────────▼────────────┐
              │  frontend (nginx)       │  static SPA + reverse proxy
              │  /healthz  /api/* ──────┼───┐
              └─────────────────────────┘   │ internal network (no public port)
                                            ▼
                                ┌───────────────────────┐
                                │ backend (uvicorn,      │
                                │ non-root, /health,     │
                                │ /ready, SSE)           │
                                └───────────┬────────────┘
                                            ▼
                                ┌───────────────────────┐
                                │ db (postgres:15)       │  volume: pgdata
                                └───────────────────────┘
   restart: unless-stopped · healthchecks gate startup order (db→backend→frontend)
```

### 2b. Kubernetes (namespace: resume-screening)
```
          Ingress / LoadBalancer
                  │
        ┌─────────▼─────────┐
        │ Service: frontend │ (ClusterIP :80)
        └─────────┬─────────┘
            Deployment: frontend  (replicas: 2, nginx, probes /healthz)
                  │ nginx proxy http://backend:8000
        ┌─────────▼─────────┐
        │ Service: backend  │ (ClusterIP :8000)
        └─────────┬─────────┘
            Deployment: backend  (replicas: 1; initContainer: alembic upgrade head)
                  │           probes: readiness /ready, liveness /health
        ┌─────────▼─────────┐
        │ Service: postgres │ (headless :5432)
        └─────────┬─────────┘
            StatefulSet: postgres ── PVC postgres-data (5Gi)
   Config: ConfigMaps (non-secret) + Secrets (JWT, DB URL, API keys)
```

---

## 3. Network Flow

```
Browser ──HTTPS──> nginx (frontend)
   │  GET /                     -> static index.html / assets (SPA fallback)
   │  GET /assets/*             -> long-cached hashed bundles
   │  * /api/<path>             -> proxy_pass backend:8000/<path>   (prefix stripped)
   │  GET /api/events/stream    -> proxy (buffering OFF, 1h read timeout) = SSE
   └  GET /healthz              -> 200 (nginx-local, no backend dependency)

backend:8000
   │  business endpoints (JWT bearer; ownership-scoped)
   │  /health  (liveness, always 200)   /ready (503 until deps up)
   │  /metrics (operational JSON)        /events/stream (JWT via ?token=)
   └  DB over 5432 (psycopg)            queue worker thread → pipeline → SSE publish
```

Ports: **8080** (prod compose, public) · **8000** backend (internal) · **5432**
postgres (internal). In Kubernetes, only the Ingress/frontend Service is exposed.

---

## 4. Container Architecture

```
backend image (multi-stage)                 frontend image (multi-stage)
┌──────────────────────────────┐            ┌──────────────────────────────┐
│ builder: python:3.11-slim     │            │ build: node:20-alpine         │
│  + build-essential            │            │  npm ci → vite build → /dist  │
│  venv /opt/venv (pip install) │            └───────────────┬──────────────┘
└───────────────┬──────────────┘                            │ COPY --from=build /dist
                │ COPY --from=builder /opt/venv              ▼
┌───────────────▼──────────────┐            ┌──────────────────────────────┐
│ runtime: python:3.11-slim     │            │ runtime: nginx:1.27-alpine    │
│  non-root user "app"          │            │  nginx.conf (SPA + /api proxy)│
│  /data/uploads (writable)     │            │  /usr/share/nginx/html = dist │
│  HEALTHCHECK -> /health        │            │  HEALTHCHECK -> /healthz       │
│  CMD uvicorn :8000            │            │  CMD nginx                    │
└──────────────────────────────┘            └──────────────────────────────┘
No build tools, pip cache, tests, or .venv in either runtime image (.dockerignore).
```

---

## 5. Scaling Strategy

```
                 stateless, scale freely          single-writer
   ┌────────────┐   ┌────────────┐   ┌────────────┐   ┌────────────┐
   │  Ingress   │──>│ frontend×N │──>│ backend×?  │──>│ postgres   │
   └────────────┘   └────────────┘   └─────┬──────┘   └────────────┘
                                           │ to scale backend >1 replica:
                                           ▼
                    Redis (queue + cache + SSE pub/sub) ── workers×M  ── S3/R2 storage
```

- **Frontend:** horizontal now (static + proxy); add replicas + HPA on CPU.
- **Backend:** single replica today — in-memory queue/cache/metrics/SSE are
  per-process. Switch `QUEUE_PROVIDER=redis`, `CACHE_PROVIDER=redis`,
  `STORAGE_PROVIDER=s3`, and back the EventBroker with Redis pub/sub; then split
  API pods from worker pods and add an HPA. (Abstractions + skeletons already exist.)
- **Postgres:** single writer; use managed DB or an operator for HA + backups.
- **Observability:** scrape per-pod `/metrics`; aggregate (Prometheus) once multi-pod.
```
```
