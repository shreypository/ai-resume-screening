# Kubernetes Manifests (Phase 8, F5)

**Status: authored, NOT deployed.** These manifests describe a production-shaped
deployment for review and as a starting point. They are structurally valid YAML;
apply only after setting real secrets and a container registry.

## Layout

```
k8s/
├── namespace.yaml              resume-screening namespace
├── kustomization.yaml          apply everything: kubectl apply -k k8s/
├── backend/
│   ├── configmap.yaml          non-secret config (providers, CORS, log level)
│   ├── secret.yaml             TEMPLATE: JWT_SECRET_KEY, DATABASE_URL, API keys
│   ├── deployment.yaml         migrate initContainer + uvicorn, probes, limits
│   └── service.yaml            ClusterIP "backend":8000
├── frontend/
│   ├── configmap.yaml          runtime contract (API base baked at build)
│   ├── deployment.yaml         nginx static + /api proxy, probes, limits (2 replicas)
│   └── service.yaml            ClusterIP "frontend":80 (front with an Ingress)
└── postgres/
    ├── secret.yaml             TEMPLATE: POSTGRES_USER/PASSWORD/DB
    ├── pvc.yaml                PersistentVolumeClaim postgres-data (5Gi)
    ├── statefulset.yaml        postgres:15, probes, limits, PVC mount
    └── service.yaml            headless "postgres":5432
```

Service names are load-bearing: the frontend nginx proxies to `http://backend:8000`
and the backend's `DATABASE_URL` targets host `postgres`. Keep those names.

## Apply (after configuring secrets)

```bash
kubectl apply -k k8s/                  # or apply files individually, in order
kubectl -n resume-screening get pods
kubectl -n resume-screening port-forward svc/frontend 8080:80
```

Probes map to the app's own endpoints: backend readiness `/ready` (503 until DB +
storage + queue + vector are up), backend liveness `/health`, frontend `/healthz`,
postgres `pg_isready`.

## Scaling Strategy

**Frontend — horizontally scalable now.** Stateless static assets + reverse proxy.
Increase `replicas`; front with an Ingress/LoadBalancer; add an HPA on CPU.

**Backend — currently single-replica by design.** The Phase 7 queue, SSE event
broker, metrics registry, and cache are **in-process**, so two replicas would each
run an independent worker, emit SSE only to their own connections, and keep separate
counters. To scale out:

1. **Queue:** set `QUEUE_PROVIDER=redis` and run dedicated worker Deployments
   (the `RedisTaskQueue` skeleton + `run_evaluation` handler are already in place).
2. **Cache:** set `CACHE_PROVIDER=redis` so all replicas share cache + hit/miss stats.
3. **SSE:** back the `EventBroker` with Redis pub/sub so any replica can fan an event
   to clients connected to any other replica.
4. **Storage:** set `STORAGE_PROVIDER=s3` (or `r2`) so uploads are shared/durable
   instead of per-pod `emptyDir`.
5. **Metrics:** scrape per-pod and aggregate (or export to Prometheus).

Once 1–5 are in place, raise backend `replicas`, add an HPA, and run the workers as a
separate Deployment so API latency and screening throughput scale independently.

**Postgres — single writer.** Use a managed database (RDS/Cloud SQL) or an operator
(CloudNativePG/Zalando) for HA, backups, and failover instead of this single
StatefulSet in production.
