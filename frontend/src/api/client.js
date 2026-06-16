const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

// --- auth wiring (single source of truth, no duplication in callers) ---
// Initialized synchronously from storage so the very first request after a page
// refresh already carries the token.
let authToken = (() => {
  try {
    return localStorage.getItem("token");
  } catch {
    return null;
  }
})();

let onUnauthorized = null;

export function setAuthToken(token) {
  authToken = token || null;
}

export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function req(path, opts = {}, { auth = true } = {}) {
  const headers = { ...(opts.headers || {}) };
  if (auth && authToken) headers["Authorization"] = `Bearer ${authToken}`;

  let res;
  try {
    res = await fetch(`${BASE}${path}`, { ...opts, headers });
  } catch {
    throw new ApiError("Cannot reach the server. Is the backend running?", 0, "network_error");
  }

  // Centralized expired/invalid-token handling -> let the app log out + redirect.
  if (res.status === 401 && auth && onUnauthorized) {
    onUnauthorized();
  }

  if (!res.ok) {
    let message = res.statusText || "Request failed";
    let code = "error";
    try {
      const body = await res.json();
      message = body.message || body.detail || message;
      code = body.error || code;
    } catch {
      // non-JSON error body; keep the status text
    }
    throw new ApiError(message, res.status, code);
  }

  return res.status === 204 ? null : res.json();
}

const json = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  // --- auth ---
  auth: {
    register: (body) => req("/auth/register", json(body), { auth: false }),
    login: (email, password) =>
      req("/auth/login", json({ email, password }), { auth: false }),
    me: () => req("/auth/me"),
    logout: () => req("/auth/logout", { method: "POST" }),
  },

  // --- jobs ---
  listJobs: () => req("/jobs"),
  getJob: (id) => req(`/jobs/${id}`),
  createJob: (body) => req("/jobs", json(body)),

  // --- evaluations ---
  listEvaluations: (jobId) => req(`/jobs/${jobId}/evaluations`),
  getEvaluation: (id) => req(`/evaluations/${id}`),

  // --- candidates ---
  uploadResume: (jobId, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return req(`/jobs/${jobId}/candidates`, { method: "POST", body: fd });
  },

  // --- phase 5: recruiter intelligence ---
  compareCandidates: (jobId, evaluationIds) =>
    req(`/jobs/${jobId}/compare`, json({ evaluation_ids: evaluationIds })),
  explainRanking: (jobId, a, b) =>
    req(`/jobs/${jobId}/explain-ranking`, json({ evaluation_id_a: a, evaluation_id_b: b })),
  getAnalytics: (jobId) => req(`/jobs/${jobId}/analytics`),
  getInsights: (jobId) => req(`/jobs/${jobId}/insights`),
  getSkillGap: (evaluationId) => req(`/evaluations/${evaluationId}/skill-gap`),
  getChat: (evaluationId) => req(`/evaluations/${evaluationId}/chat`),
  askChat: (evaluationId, question) =>
    req(`/evaluations/${evaluationId}/chat`, json({ question })),

  // --- phase 6: semantic search / RAG ---
  searchCandidates: (q, { limit = 10, offset = 0 } = {}) =>
    req(`/candidates/search?q=${encodeURIComponent(q)}&limit=${limit}&offset=${offset}`),
  similarCandidates: (evaluationId, limit = 5) =>
    req(`/evaluations/${evaluationId}/similar?limit=${limit}`),
  globalChat: (question) => req("/search/chat", json({ question })),
  listShortlists: () => req("/shortlists"),
  createShortlist: (name, query) => req("/shortlists", json({ name, query })),
  getShortlist: (id, limit = 10) => req(`/shortlists/${id}?limit=${limit}`),
  deleteShortlist: (id) => req(`/shortlists/${id}`, { method: "DELETE" }),

  // --- phase 7: observability / readiness ---
  getMetrics: () => req("/metrics"),
  getReady: () => req("/ready"),

  // --- phase 7b: admin ---
  admin: {
    metrics: () => req("/admin/metrics"),
    auditLogs: ({ action, limit = 50, offset = 0 } = {}) => {
      const qs = new URLSearchParams();
      if (action) qs.set("action", action);
      qs.set("limit", limit);
      qs.set("offset", offset);
      return req(`/admin/audit-logs?${qs.toString()}`);
    },
    health: () => req("/admin/health"),
  },
};

/**
 * Open a Server-Sent Events stream of live platform events (Phase 7B, F1).
 *
 * The browser EventSource API can't set an Authorization header, so the JWT is
 * passed as a query param (the backend validates it the same way). Returns the
 * EventSource so callers can `.close()` it on unmount.
 *
 * @param {string} token   - JWT access token
 * @param {object} handlers - { onEvent, onError, types: { "evaluation.completed": fn, ... } }
 */
export function openEventStream(token, { onEvent, onError, types = {} } = {}) {
  if (!token || typeof EventSource === "undefined") return null;
  const url = `${BASE}/events/stream?token=${encodeURIComponent(token)}`;
  const es = new EventSource(url);

  const parse = (e) => {
    try {
      return JSON.parse(e.data);
    } catch {
      return null;
    }
  };

  // Named SSE events (event: <type>) dispatched by the backend.
  for (const [type, fn] of Object.entries(types)) {
    es.addEventListener(type, (e) => fn(parse(e), e));
  }
  // Generic catch-all (the default "message" event + a manual fan-out).
  if (onEvent) {
    es.addEventListener("message", (e) => onEvent(parse(e), e));
    for (const type of ["evaluation.completed", "candidate.added", "queue.status"]) {
      if (!types[type]) es.addEventListener(type, (e) => onEvent(parse(e), e));
    }
  }
  if (onError) es.onerror = onError;
  return es;
}
