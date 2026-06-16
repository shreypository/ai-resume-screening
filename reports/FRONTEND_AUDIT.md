# FRONTEND AUDIT

**Scope:** `frontend/src`
**Date:** 2026-06-15
**Verdict:** A clean, compact React 18 + Vite SPA that correctly implements the core flow (list jobs → create job → upload resumes → poll ranking → drill into detail). It is appropriate for a demo but **thin on robustness**: no router, no real state management, primitive error handling (`alert`/`console.error`), unconditional 3s polling that never stops, and no production serving path.

---

## React architecture — ADEQUATE FOR SCOPE

- `main.jsx` → `App.jsx` → `JobForm` / `JobView` → `EvaluationDetail`. Sensible component tree.
- Functional components + hooks throughout. `useCallback`/`useRef` used correctly in `JobView`.
- **No router** (no `react-router`). Navigation is `activeJob` state in `App`. Deep-linking to a job/candidate is impossible; refresh loses context. Fine for a prototype, limiting for a real product.
- **No design system / component library**; hand-rolled CSS classes. Consistent but unscalable.

## API integration — GOOD, MINIMAL

- `api/client.js` is a tidy `fetch` wrapper; `VITE_API_URL` with localhost fallback; handles `204`.
- Endpoints used exactly match the backend (see API_CONTRACT_AUDIT.md — no mismatches).
- **Gaps:**
  - No request timeout / `AbortController` — a hung backend hangs the UI call forever.
  - No retry/backoff.
  - No auth header plumbing (because there is no auth at all — see SECURITY_AUDIT.md).
  - Errors are surfaced as raw `err.message` (which is the backend's raw text/exception) via `alert()` — ugly and leaks server internals.

## Component design — DECENT

- `JobForm`: controlled inputs, comma-split skills, disabled state while busy. Solid small form. No field validation beyond "title required."
- `JobView`: ranking table, upload handler, conditional row click (only `completed` rows open). Reasonable.
- `EvaluationDetail`: drawer with score bars, matched/missing chips, strengths/concerns, questions. Good defensive `|| {}` / `|| []` guards against missing JSONB fields.
- **Anti-patterns:**
  - `key={i}` (array index) used for questions, strengths, concerns lists — can cause reconciliation bugs if lists reorder. Low impact here.
  - Inline render helpers (`ScoreBadge`, `StatusBadge`, `Bars`) are fine.

## State management — MINIMAL

- Local `useState` only; no Context/Redux/Zustand. Acceptable at this size.
- `App` owns `jobs` + `activeJob`; `JobView` owns `rows`/`selected`. No shared cache → after creating a job, `refresh()` refetches the whole list (fine).
- **Stale-closure risk:** none obvious; `load` is memoized on `job.id`.

## Error handling — WEAK

- Pattern is uniformly `try { ... } catch (e) { console.error(e) }` or `alert("... " + err.message)`.
- **No error boundaries** — a render error in any component blanks the app.
- Failed initial `listJobs()` only logs to console; the sidebar silently shows nothing with no error message to the user.
- `EvaluationDetail` returns `null` on fetch failure — the drawer just never appears, with no feedback.

## Loading states — PARTIAL

- `App`: `loading` flag shows "Loading…" for jobs. ✅
- `JobForm`/`JobView` upload: `busy`/`uploading` flags with button text swap. ✅
- `EvaluationDetail`: returns `null` until data arrives — **no spinner**, drawer pops in abruptly. ✅-ish.
- Ranking table shows an empty-state row. ✅

## Polling — INEFFICIENT (real issue)

- `JobView` polls `listEvaluations` every **3s unconditionally** via `setInterval`, and **never stops** — even when every candidate is `completed`/`failed`. This is wasted load on the browser and backend forever while the tab is open. It should stop polling once no row is `pending`/`processing`. The comment says "poll while any candidate is still processing" but the code does not implement that condition.

## Build / tooling — INCOMPLETE FOR PROD

- Vite + `@vitejs/plugin-react`, React 18. Fine.
- **No `package-lock.json`** → non-reproducible installs.
- **No tests** (no vitest/RTL), no lint (no eslint config), no prettier.
- `import React` in every file is unnecessary with the modern JSX transform (harmless).
- Production: the app is only ever run via `npm run dev` (see DEPLOYMENT_AUDIT.md) — `npm run build` output is never served.

## Accessibility / UX — NOT ADDRESSED

- Clickable `<tr>` rows and a `<div className="brand" onClick>` are not keyboard-accessible (no `role`/`tabIndex`/key handlers).
- File `<input>` is visually hidden behind a `<label>` — okay.
- No focus management when the drawer opens; backdrop click closes (good), but no Escape handler.

---

## Frontend priorities
1. **Stop polling when nothing is pending/processing** (and pause when tab hidden).
2. Replace `alert`/silent-console errors with inline UI error states + an error boundary.
3. Add request timeouts (`AbortController`).
4. Add a production build/serve path (multi-stage Docker → nginx) and a lockfile + `npm ci`.
5. Add `react-router` for deep-linkable jobs/candidates once beyond demo scope.
