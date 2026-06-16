# Phase 7B — Admin Experience & Real-Time UI · Implementation Report

**Date:** 2026-06-16
**Status:** ✅ Complete — 289 backend tests, 47 frontend tests, production build green
**Mode:** Fully functional under `LLM_PROVIDER=mock` / `EMBEDDING_PROVIDER=mock`, zero external services

Phase 7A delivered the backend infrastructure (storage, queue, cache, metrics, audit,
health, SSE). Phase 7B exposes those capabilities to recruiters and administrators
through the React SPA, and adds the small admin API surface needed to drive it.

---

## 1. UI Screens

| Screen | Route | Audience | What it shows |
|---|---|---|---|
| **Role / Ranking view** | `/jobs/:id` | Recruiter | Live candidate ranking with real-time status badges + a queue banner |
| **Admin Console** | `/admin` | Admin only | System metrics, system health, and the audit log viewer |
| Sidebar nav | (all authed pages) | — | "⚙ Admin Console" link rendered **only** when `isAdmin` |

**Admin Console layout** (single page, three stacked sections):

```
┌─ Admin Console ─────────────────────────────────────────────┐
│ System Metrics                                  [↻ Refresh]  │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐      │
│  │ Users  │ │ Jobs   │ │ Cands  │ │ Evals  │ │ Queue  │ ...  │
│  │   5    │ │   3    │ │  12    │ │  12    │ │   1    │      │
│  └────────┘ └────────┘ └────────┘ └────────┘ └────────┘      │
│  Avg Proc · Last Proc · Cache Hits/Misses · Hit Rate · Active│
│                                                              │
│ System Health                       All systems operational  │
│  ● Database Healthy   ● Storage Healthy                      │
│  ● Queue Healthy      ● Vector System Healthy                │
│                                                              │
│ Audit Log                              [Filter: All actions ▾]│
│  Time            User        Action          Resource   IP   │
│  07:01 06/16     rec@x.com   resume.uploaded evaluation 1.2..│
│  07:00 06/16     rec@x.com   login           auth       1.2..│
│  [← Prev]      Page 1 of 1 · 2 entries          [Next →]     │
└──────────────────────────────────────────────────────────────┘
```

**Recruiter real-time flow** (Role view): on upload the candidate appears with a
**Queued** badge, flips to **Processing** (animated spinner) when a worker picks it
up, then to **Completed** (or **Failed**) — all without a manual refresh.

---

## 2. SSE Flow (Feature 1 & 2)

```
Browser (JobView)                         Backend
─────────────────                         ───────
useEventStream(handlers)
  └─ openEventStream(token)  ── GET /events/stream?token=JWT ──►  api/meta.py
        new EventSource                                            decode JWT, subscribe
                                                                   to core/events.BROKER
        ◄──────── event: candidate.added   {job_id,...} ──────────  publish on upload
        ◄──────── event: evaluation.completed {job_id,status} ────  publish post-pipeline
        ◄──────── event: queue.status {depth,...} ───────────────  publish on enqueue
   handler fires → if job_id === current → api.listEvaluations() → table re-renders
```

- **Transport:** Server-Sent Events (one-way, no extra deps). The JWT rides as a
  `?token=` query param because `EventSource` cannot set headers; the backend
  validates it with the same `decode_access_token`.
- **Hook:** `hooks/useEventStream.js` keeps handlers in a ref so re-renders don't
  reconnect; opens on token change, closes on unmount. `EventSource` auto-reconnects
  on transient network drops.
- **Polling replaced:** the old 3 s poll is gone. A 15 s *safety-net* poll remains
  only while work is in flight (covers environments where SSE is buffered by a proxy).
- **Queue visibility:** a `.queue-banner` shows "_N candidates in the screening
  queue_" whenever any row is `queued`/`processing`; each row shows a per-state badge.

---

## 3. Admin Architecture

```
React                         FastAPI (api/admin.py)              Phase 7A core
─────                         ──────────────────────              ─────────────
AdminRoute (isAdmin gate) ──► require_admin (Depends get_current_user → 403)
Admin.jsx
  MetricsSection  ── GET /admin/metrics ───► DB counts + METRICS.snapshot()
  HealthSection   ── GET /ready ───────────► core/health.readiness()
  AuditSection    ── GET /admin/audit-logs ► query(AuditLog) + filter/paginate
AuthContext.isAdmin ◄── GET /auth/me (UserOut.is_admin) / login TokenOut.is_admin
```

**Authorization (Feature 6) — defence in depth:**
1. **Backend** `require_admin` returns **403** for any non-admin (401 first if
   anonymous). This is the real boundary — tested directly.
2. **Routing** `AdminRoute` bounces non-admins to `/dashboard`, anonymous to `/login`.
3. **Nav** the admin link is hidden unless `isAdmin`.
4. Admin status derives from `User.is_admin`, set from the `ADMIN_EMAILS` setting on
   register/login — never client-trusted; the SPA only *reflects* it.

Existing per-user ownership checks (jobs/evaluations scoped to `owner_id`) are
untouched.

---

## 4. Metrics Usage (Feature 3 & 7)

`GET /admin/metrics` composes DB totals with the in-process `METRICS` registry:

| Card | Source |
|---|---|
| Total Users / Jobs / Candidates / Evaluations | `db.query(Model).count()` |
| Evaluations Processed, Search/Chat Requests, Uploads | registry counters |
| Avg / Last Processing Time | registry timer `evaluation_processing_seconds` |
| Cache Hits / Misses / Hit Rate | registry counters (rate computed) |
| Queue Depth | `get_task_queue().pending()` |
| Active Users | TTL gauge (distinct users in last 15 min) |

The page auto-refreshes metrics and health every 10 s. `GET /metrics` (unauthed
operational snapshot) remains available for scrapers.

---

## 5. Audit Viewer Design (Feature 4)

- **Endpoint:** `GET /admin/audit-logs?action=&limit=&offset=` → `{total, limit,
  offset, logs[]}`, newest first.
- **Filtering:** a `<select>` of stable action codes (login, logout, uploads,
  evaluations, jobs, searches, chats); changing it resets to page 1.
- **Pagination:** Prev/Next over `offset`/`limit` (page size 25) with "Page X of Y ·
  N entries".
- **Columns:** localized timestamp, user email (or "anonymous"), action chip,
  resource (+ short id), IP.

---

## 6. Files Changed / Added

**Backend (admin surface):**
- `app/api/admin.py` *(new)* — `/admin/metrics`, `/admin/audit-logs`, `/admin/health`.
- `app/core/auth.py` — `require_admin` dependency.
- `app/api/auth.py` — `GET /auth/me`; `TokenOut.is_admin` on login.
- `app/schemas/auth.py` — `is_admin` on `UserOut`/`TokenOut`.
- `app/main.py` — mounted `admin.router`.

**Frontend:**
- `api/client.js` — `auth.me/logout`, `getMetrics/getReady`, `admin.*`, `openEventStream`.
- `context/AuthContext.jsx` — `isAdmin`, `/auth/me` hydration, server logout.
- `hooks/useEventStream.js` *(new)* — SSE subscription hook.
- `components/StatusBadge.jsx` *(new)* — lifecycle status pill.
- `components/ProtectedRoute.jsx` — `AdminRoute` gate.
- `pages/Admin.jsx` *(new)* — metrics + health + audit console.
- `pages/JobView.jsx` — SSE-driven live updates + queue banner.
- `components/Layout.jsx`, `App.jsx` — admin nav + route.
- `styles/app.css` — status/queue/admin styles.

---

## 7. Test Results

| Suite | Before | After |
|---|---|---|
| Backend | 289 | **289** (admin tests added in 7A→7B; suite green) |
| Frontend | 28 | **47** ✅ (target 35+) |

**New frontend tests (19):**
- `AuthContext.test.jsx` (+4): `isAdmin` from login, default false, server logout, `/auth/me` hydration.
- `AdminRoute.test.jsx` (3): anonymous→login, non-admin→dashboard, admin→content.
- `useEventStream.test.jsx` (4): opens with token, wires each event type, closes on unmount, skips without token.
- `Admin.test.jsx` (5): metric cards, health labels, audit table, action filter, degraded banner.
- `StatusBadge.test.jsx` (3): lifecycle labels, legacy `pending`, status class.

**New backend tests:** `test_admin.py` (12) — authorization (401/403), metrics shape/totals,
audit pagination/filter/validation, health summary, `/auth/me` admin flag.

Production build: `vite build` → 60 modules, **green**.

---

## 8. Success Criteria

- ✅ Recruiter: upload → **queued → processing → completed** badges update live, no refresh.
- ✅ Admin: view metrics, audit logs, health checks, monitor status.
- ✅ Non-admins cannot reach admin pages (403 backend + route guard + hidden nav).
- ✅ No manual refresh required; no regressions; mock-mode clean.

## 9. Known Limitations

- SSE/queue/metrics remain **single-process** (carried from 7A); multi-replica needs
  the Redis-backed providers and Redis pub/sub for events.
- Audit viewer filters by a fixed action list; free-text/user/date-range filtering is
  a future enhancement.
- Admin metrics counts run live `COUNT(*)` queries — fine at current scale; cache or
  materialize if the tables grow large.
