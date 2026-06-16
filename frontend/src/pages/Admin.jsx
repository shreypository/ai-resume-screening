import React, { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client.js";
import { Button, EmptyState, Spinner } from "../components/ui.jsx";
import { useToast } from "../context/ToastContext.jsx";

const ACTION_OPTIONS = [
  { value: "", label: "All actions" },
  { value: "login", label: "Logins" },
  { value: "logout", label: "Logouts" },
  { value: "resume.uploaded", label: "Uploads" },
  { value: "candidate.evaluated", label: "Evaluations" },
  { value: "job.created", label: "Jobs created" },
  { value: "search.semantic", label: "Searches" },
  { value: "chat.recruiter", label: "Chats" },
];

const PAGE_SIZE = 25;

function fmtSeconds(s) {
  if (!s) return "—";
  return s < 1 ? `${Math.round(s * 1000)} ms` : `${s.toFixed(2)} s`;
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export default function Admin() {
  return (
    <div className="admin">
      <h2>Admin Console</h2>
      <p className="muted">Platform metrics, system health, and the audit trail.</p>
      <MetricsSection />
      <HealthSection />
      <AuditSection />
    </div>
  );
}

/* ----------------------------- metrics (F3, F7) ----------------------------- */
function MetricsSection() {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setData(await api.admin.metrics());
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) {
        toast.error(err.message || "Could not load metrics");
      }
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    load();
    const t = setInterval(load, 10000); // live refresh
    return () => clearInterval(t);
  }, [load]);

  if (loading && !data) return <Spinner label="Loading metrics…" />;
  if (!data) return null;

  const { totals, activity, performance, cache, queue, active_users } = data;
  const cards = [
    { label: "Total Users", value: totals.users },
    { label: "Total Jobs", value: totals.jobs },
    { label: "Total Candidates", value: totals.candidates },
    { label: "Evaluations", value: totals.evaluations },
    { label: "Evaluations Processed", value: activity.evaluations_processed },
    { label: "Search Requests", value: activity.search_requests },
    { label: "Chat Requests", value: activity.chat_requests },
    { label: "Uploads", value: activity.uploads },
    { label: "Queue Depth", value: queue.depth },
    { label: "Active Users", value: active_users },
    { label: "Avg Processing Time", value: fmtSeconds(performance.avg_processing_seconds) },
    { label: "Last Processing Time", value: fmtSeconds(performance.last_processing_seconds) },
    { label: "Cache Hits", value: cache.hits },
    { label: "Cache Misses", value: cache.misses },
    {
      label: "Cache Hit Rate",
      value: cache.hit_rate == null ? "—" : `${Math.round(cache.hit_rate * 100)}%`,
    },
  ];

  return (
    <section className="admin-section" aria-label="System metrics">
      <div className="admin-section-head">
        <h3>System Metrics</h3>
        <Button variant="ghost" onClick={load}>↻ Refresh</Button>
      </div>
      <div className="metric-grid">
        {cards.map((c) => (
          <div key={c.label} className="metric-card">
            <div className="metric-value">{c.value}</div>
            <div className="metric-label">{c.label}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

/* ----------------------------- health (F5) ----------------------------- */
function HealthSection() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setHealth(await api.getReady());
    } catch (err) {
      // /ready returns 503 (an ApiError) when degraded — still informative.
      if (err instanceof ApiError && err.status === 503) {
        setHealth({ ready: false, checks: [] });
      } else {
        setHealth(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [load]);

  if (loading && !health) return <Spinner label="Checking system health…" />;

  const checks = health?.checks || [];
  return (
    <section className="admin-section" aria-label="System health">
      <div className="admin-section-head">
        <h3>System Health</h3>
        <span className={`health-overall ${health?.ready ? "ok" : "bad"}`}>
          {health?.ready ? "All systems operational" : "Degraded"}
        </span>
      </div>
      <div className="health-grid">
        {checks.length === 0 && <p className="muted small">No health data.</p>}
        {checks.map((c) => (
          <div key={c.name} className={`health-card ${c.healthy ? "ok" : "bad"}`}>
            <span className={`health-dot ${c.healthy ? "ok" : "bad"}`} aria-hidden="true" />
            <div>
              <div className="health-name">{labelFor(c.name)}</div>
              <div className="muted small">
                {c.healthy ? "Healthy" : "Unhealthy"} · {c.detail}
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

const HEALTH_LABELS = {
  database: "Database",
  storage: "Storage",
  queue: "Queue",
  vector_system: "Vector System",
};
const labelFor = (name) => HEALTH_LABELS[name] || name;

/* ----------------------------- audit log (F4) ----------------------------- */
function AuditSection() {
  const toast = useToast();
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await api.admin.auditLogs({ action, limit: PAGE_SIZE, offset }));
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) {
        toast.error(err.message || "Could not load audit logs");
      }
    } finally {
      setLoading(false);
    }
  }, [action, offset, toast]);

  useEffect(() => {
    load();
  }, [load]);

  const total = data?.total || 0;
  const logs = data?.logs || [];
  const page = Math.floor(offset / PAGE_SIZE) + 1;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <section className="admin-section" aria-label="Audit log">
      <div className="admin-section-head">
        <h3>Audit Log</h3>
        <select
          aria-label="Filter by action"
          value={action}
          onChange={(e) => {
            setOffset(0);
            setAction(e.target.value);
          }}
        >
          {ACTION_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      </div>

      {loading && !data ? (
        <Spinner label="Loading audit log…" />
      ) : logs.length === 0 ? (
        <EmptyState title="No audit entries" hint="Activity will appear here as it happens." />
      ) : (
        <>
          <table className="audit-table">
            <thead>
              <tr><th>Time</th><th>User</th><th>Action</th><th>Resource</th><th>IP</th></tr>
            </thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="muted small">{fmtTime(l.timestamp)}</td>
                  <td>{l.user_email || <span className="muted">anonymous</span>}</td>
                  <td><span className="audit-action">{l.action}</span></td>
                  <td className="muted small">
                    {l.resource}{l.resource_id ? ` · ${l.resource_id.slice(0, 8)}` : ""}
                  </td>
                  <td className="muted small">{l.ip || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="audit-pager">
            <Button
              variant="ghost"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              ← Prev
            </Button>
            <span className="muted small">Page {page} of {pages} · {total} entries</span>
            <Button
              variant="ghost"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next →
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
