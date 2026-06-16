# Phase 4 — Frontend Authentication & Recruiter Experience: Implementation Report

**Date:** 2026-06-15
**Engineer:** Senior Frontend / Product / UX Engineer
**Scope:** Frontend (`frontend/`). No backend changes.
**Status:** ✅ Complete. **Frontend 12/12 tests pass · Backend 73/73 tests pass · production build compiles.** The React app is now fully compatible with the JWT-secured backend and usable end-to-end.

---

## 1. Files changed

### New files
| File | Purpose |
|---|---|
| `src/context/AuthContext.jsx` | Auth state + `login/register/logout`, token persistence, central 401 handling. |
| `src/context/ToastContext.jsx` | App-wide success/error/info notifications (replaces `alert`). |
| `src/components/ProtectedRoute.jsx` | `ProtectedRoute` + `PublicOnlyRoute` route guards. |
| `src/components/Layout.jsx` | Authenticated shell: topbar (user + logout), job sidebar, `<Outlet/>`. |
| `src/components/ui.jsx` | Reusable `Button`, `Spinner`, `EmptyState`, `Field`, `FormError`. |
| `src/components/EvaluationContent.jsx` | Presentational evaluation detail, shared by drawer + page. |
| `src/pages/Login.jsx` | Login page with validation + friendly errors. |
| `src/pages/Register.jsx` | Registration with full_name/email/password/confirm + validation. |
| `src/pages/Dashboard.jsx` | Dashboard landing (empty state / call to action). |
| `src/pages/EvaluationPage.jsx` | Standalone `/evaluations/:id` route (deep-linkable). |
| `src/test/setup.js`, `src/test/helpers.js` | Vitest setup + JWT test helper. |
| `src/context/AuthContext.test.jsx` | 6 tests: login/register/logout/persistence/expiry. |
| `src/components/ProtectedRoute.test.jsx` | 2 tests: redirect vs. render. |
| `src/pages/Login.test.jsx` | 4 tests: validation + success + error. |

### Modified files
| File | Change |
|---|---|
| `src/api/client.js` | Attaches `Authorization: Bearer`, parses the `{success,error,message}` envelope into `ApiError`, central 401 hook. |
| `src/main.jsx` | `BrowserRouter` + `AuthProvider` + `ToastProvider` wrapping `App`. |
| `src/App.jsx` | Now the route table (was the whole UI). |
| `src/pages/JobView.jsx` | Route page (`/jobs/:id`); 404/ownership handling; polling stops when idle; toasts. |
| `src/components/JobForm.jsx` | Inline validation + toasts (no `alert`). |
| `src/components/EvaluationDetail.jsx` | Drawer with loading/error states, uses shared content. |
| `src/styles/app.css` | Auth pages, toasts, buttons, fields, spinner, empty states, **responsive** rules. |
| `package.json` | `react-router-dom`; dev: `vitest`, Testing Library, `jsdom`; `test` scripts. |
| `vite.config.js` | Vitest (jsdom) config. |

---

## 2. Routing architecture

React Router v6, `BrowserRouter`. Routes are grouped by access level:

```
/login          → PublicOnlyRoute → Login         (redirects to /dashboard if authed)
/register       → PublicOnlyRoute → Register
                ┌ ProtectedRoute (redirect → /login if not authed)
/dashboard      │   └ Layout (topbar + job sidebar + <Outlet/>) → Dashboard
/jobs/:id       │   └ Layout → JobView
/evaluations/:id│   └ EvaluationPage (standalone, deep-linkable)
                └
/  and  *       → Navigate → /dashboard
```

- **`ProtectedRoute`** renders `<Outlet/>` when authenticated, else `<Navigate to="/login" state={{from}}/>` — after login the user is returned to where they were headed.
- **`PublicOnlyRoute`** keeps logged-in users out of the auth pages.
- **`Layout`** owns the job-list sidebar (NavLinks to `/jobs/:id` with active styling) and the "New role" form, so navigation persists across the dashboard and job views.
- **`/jobs/:id` and `/evaluations/:id`** are fully deep-linkable (and survive refresh via the dev server's SPA fallback).

## 3. Auth architecture

- **`AuthContext`** is the single source of truth: `{ token, currentUser, isAuthenticated, login(), register(), logout() }`.
- **Persistence:** token + user are written to `localStorage`; on load they're rehydrated, and an **expired token is discarded** client-side (JWT `exp` decoded without verification — purely a UX optimization; the server remains authoritative).
- **`register()` auto-logs-in** after a successful registration so the user lands straight in the app.
- **No duplicated auth logic** — the API client owns the wiring:
  - `setAuthToken()` keeps the bearer token in sync with context; it's also initialized synchronously from storage so the first request after refresh is already authenticated.
  - `setUnauthorizedHandler()` lets `AuthContext` register a single 401 callback → `logout()`; `ProtectedRoute` then redirects to `/login`. So **expired/invalid tokens anywhere** flow through one place.
- **Error mapping:** every non-2xx response becomes a typed `ApiError(message, status, code)` from the backend envelope, so UI can branch on `status` (401 → "Invalid email or password", 409 → "email exists", 404 → not-found empty states).

## 4. UI / UX improvements

- **Removed all `alert()` and `console.error`** from app code → replaced with a **toast system** (success/error) and **inline form errors**.
- **Loading indicators:** `Spinner` on roles, job, evaluation drawer, and the evaluation page.
- **Empty states:** "No roles yet", **"Select or create a role"**, **"No candidates uploaded"**, "Role not found", "Evaluation not found".
- **Validation with friendly messages:** login (required + email format), registration (required, email, ≥8 chars, **password confirmation match**), job form (title ≥2, description ≥10).
- **Polling bug fixed:** the rankings table now polls **only while a candidate is `pending`/`processing`** and stops once everything settles (previously it polled forever).
- **Dashboard polish:** cleaner topbar with the signed-in email + **Log out**; sidebar job list with active highlighting; reusable `Button`/`Field`/`EmptyState`/`Spinner`; consistent spacing; **responsive** layout (sidebar collapses, drawer goes full-width, two-column sections stack on ≤760px).
- **No external UI framework added** — kept the existing CSS-variables/hand-rolled approach; only `react-router-dom` was added as a runtime dependency.

## 5. Ownership workflow (User A vs User B)

The frontend relies on the Phase-3 backend guarantees and handles them gracefully:
- **User A** can register/login, create roles (`owner_id` set server-side), upload PDF/DOCX resumes, and view rankings + evaluation detail — all scoped to A.
- **User B** requesting A's `/jobs/:id` or `/evaluations/:id` gets a backend **404** (anti-IDOR); the UI shows a clean **"Role/Evaluation not found"** empty state rather than crashing.
- **401** anywhere (expired/edited token) triggers the central handler → logout → redirect to `/login`.
- The sidebar/list only ever shows the current user's jobs (owner-scoped `GET /jobs`).

## 6. Test results

**Frontend (`cd frontend && npm test`):**
```
✓ src/context/AuthContext.test.jsx   (6 tests)
✓ src/components/ProtectedRoute.test.jsx (2 tests)
✓ src/pages/Login.test.jsx           (4 tests)
Test Files  3 passed (3)
     Tests  12 passed (12)
```
Covers: **login** (success + bad credentials + validation), **logout** (clears token/user), **protected routes** (redirect vs render), **auth context** (login/register/logout), and **token persistence** (rehydrate across re-mount + expired-token discard).

**Production build (`npm run build`):** ✓ 48 modules transformed, `dist/` emitted (no errors).

**Backend (`cd backend && python -m pytest`):** `73 passed` — unchanged and still green.

---

## 7. Notes & follow-ups
- **Frontend Dockerfile still runs the Vite dev server** (unchanged this phase). The SPA build now works (`npm run build`); a production image should serve `dist/` via nginx with a history-API fallback — tracked from the deployment audit.
- **Token storage is `localStorage`** per the brief (survives refresh, simple). A hardening pass could move to httpOnly cookies + CSRF, add refresh tokens, and a logout-all.
- No `/auth/me` endpoint exists, so `currentUser` is derived from the JWT `sub` + the email entered at login; adding `/auth/me` later would let the UI show the full name.
- React Router prints v7 "future flag" warnings in tests — informational only.
