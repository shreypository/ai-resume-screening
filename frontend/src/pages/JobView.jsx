import React, { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client.js";
import EvaluationDetail from "../components/EvaluationDetail.jsx";
import Analytics from "../components/Analytics.jsx";
import ComparePanel from "../components/ComparePanel.jsx";
import { Button, EmptyState, Spinner } from "../components/ui.jsx";
import { StatusBadge } from "../components/StatusBadge.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { useEventStream } from "../hooks/useEventStream.js";

const recColor = { advance: "rec-advance", hold: "rec-hold", reject: "rec-reject" };
const isPending = (s) => s === "pending" || s === "queued" || s === "processing";

export default function JobView() {
  const { id } = useParams();
  const navigate = useNavigate();
  const toast = useToast();

  const [job, setJob] = useState(null);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [selected, setSelected] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [mode, setMode] = useState("ranking"); // ranking | analytics
  const [picked, setPicked] = useState([]);      // evaluation ids selected to compare
  const [comparing, setComparing] = useState(false);
  const fileRef = useRef();

  function togglePick(id) {
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  }

  const loadJob = useCallback(async () => {
    setLoading(true);
    setNotFound(false);
    try {
      setJob(await api.getJob(id));
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setNotFound(true);
      else if (!(err instanceof ApiError) || err.status !== 401) toast.error(err.message);
    } finally {
      setLoading(false);
    }
  }, [id, toast]);

  const loadRows = useCallback(async () => {
    try {
      setRows(await api.listEvaluations(id));
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setNotFound(true);
    }
  }, [id]);

  useEffect(() => {
    setSelected(null);
    setPicked([]);
    setMode("ranking");
    loadJob();
    loadRows();
  }, [id, loadJob, loadRows]);

  // Real-time updates via SSE (Phase 7B, F1): refresh the ranking when a
  // candidate is added or an evaluation completes for THIS job — no polling.
  useEventStream({
    onCandidateAdded: (d) => {
      if (d?.job_id === id) loadRows();
    },
    onEvaluationCompleted: (d) => {
      if (d?.job_id === id) loadRows();
    },
  });

  // Safety net only: a slow poll while work is in flight, in case SSE is
  // unavailable (proxy buffering, etc.). Primary path is the SSE stream above.
  useEffect(() => {
    if (notFound) return undefined;
    if (!rows.some((r) => isPending(r.status))) return undefined;
    const t = setInterval(loadRows, 15000);
    return () => clearInterval(t);
  }, [rows, notFound, loadRows]);

  const inFlight = rows.filter((r) => isPending(r.status)).length;

  async function onFiles(e) {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;
    setUploading(true);
    let ok = 0;
    try {
      for (const f of files) {
        try {
          await api.uploadResume(id, f);
          ok += 1;
        } catch (err) {
          toast.error(`${f.name}: ${err.message}`);
        }
      }
      if (ok) toast.success(`Uploaded ${ok} resume${ok > 1 ? "s" : ""} — screening started`);
      await loadRows();
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  if (loading) return <Spinner label="Loading role…" />;

  if (notFound) {
    return (
      <EmptyState
        title="Role not found"
        hint="It may have been removed, or you don't have access to it."
        action={<Button variant="primary" onClick={() => navigate("/dashboard")}>Back to dashboard</Button>}
      />
    );
  }

  if (!job) return null;

  return (
    <div className="jobview">
      <div className="jobview-head">
        <div>
          <h2>{job.title}</h2>
          <p className="muted">{job.description}</p>
          <div className="chips">
            {(job.required_skills || []).map((s) => <span key={s} className="chip">{s}</span>)}
          </div>
        </div>
        <label className={`upload-btn ${uploading ? "is-busy" : ""}`}>
          {uploading ? "Uploading…" : "↑ Upload resumes"}
          <input ref={fileRef} type="file" multiple accept=".pdf,.docx"
            onChange={onFiles} hidden disabled={uploading} />
        </label>
      </div>

      <div className="jobview-toolbar">
        <div className="segmented" role="tablist">
          <button className={`seg ${mode === "ranking" ? "active" : ""}`}
            onClick={() => setMode("ranking")}>Ranking</button>
          <button className={`seg ${mode === "analytics" ? "active" : ""}`}
            onClick={() => setMode("analytics")}>Analytics</button>
        </div>
        {mode === "ranking" && (
          <Button
            variant="primary"
            disabled={picked.length < 2}
            onClick={() => setComparing(true)}
          >
            Compare{picked.length ? ` (${picked.length})` : ""}
          </Button>
        )}
      </div>

      {mode === "ranking" && inFlight > 0 && (
        <div className="queue-banner" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <span>
            {inFlight} candidate{inFlight > 1 ? "s" : ""} in the screening queue —
            updates appear live as each finishes.
          </span>
        </div>
      )}

      {mode === "analytics" ? (
        <Analytics jobId={id} />
      ) : rows.length === 0 ? (
        <EmptyState
          title="No candidates uploaded"
          hint="Upload PDF or DOCX resumes to rank candidates for this role."
        />
      ) : (
        <table className="ranking">
          <thead>
            <tr><th></th><th>#</th><th>Candidate</th><th>Score</th><th>Recommendation</th><th>Status</th></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr
                key={r.id}
                className={`rankrow ${r.status === "completed" ? "clickable" : ""}`}
                onClick={() => r.status === "completed" && setSelected(r.id)}
              >
                <td onClick={(e) => e.stopPropagation()}>
                  {r.status === "completed" && (
                    <input
                      type="checkbox"
                      aria-label={`Select ${r.candidate_name} to compare`}
                      checked={picked.includes(r.id)}
                      onChange={() => togglePick(r.id)}
                    />
                  )}
                </td>
                <td>{r.score != null ? i + 1 : "—"}</td>
                <td>
                  <strong>{r.candidate_name}</strong>
                  {r.headline && <div className="muted small">{r.headline}</div>}
                </td>
                <td>{r.score != null ? <ScoreBadge score={r.score} /> : "—"}</td>
                <td>{r.recommendation
                  ? <span className={`rec ${recColor[r.recommendation]}`}>{r.recommendation}</span>
                  : "—"}</td>
                <td><StatusBadge status={r.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {selected && <EvaluationDetail id={selected} onClose={() => setSelected(null)} />}
      {comparing && (
        <ComparePanel jobId={id} evaluationIds={picked} onClose={() => setComparing(false)} />
      )}
    </div>
  );
}

function ScoreBadge({ score }) {
  const cls = score >= 70 ? "s-high" : score >= 50 ? "s-mid" : "s-low";
  return <span className={`score ${cls}`}>{score}</span>;
}
