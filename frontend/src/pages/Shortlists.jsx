import React, { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client.js";
import CandidateResultCard from "../components/CandidateResultCard.jsx";
import { Button, EmptyState, Field, Spinner } from "../components/ui.jsx";
import { useToast } from "../context/ToastContext.jsx";

/** Smart shortlists: create named, query-driven lists; ranking generated on read. */
export default function Shortlists() {
  const toast = useToast();
  const [lists, setLists] = useState([]);
  const [loading, setLoading] = useState(true);
  const [active, setActive] = useState(null);   // generated shortlist detail
  const [generating, setGenerating] = useState(false);
  const [name, setName] = useState("");
  const [query, setQuery] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setLists(await api.listShortlists());
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) toast.error(err.message);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => { refresh(); }, [refresh]);

  async function open(id) {
    setGenerating(true);
    setActive(null);
    try {
      setActive(await api.getShortlist(id, 20));
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) toast.error(err.message);
    } finally {
      setGenerating(false);
    }
  }

  async function create(e) {
    e.preventDefault();
    if (name.trim().length < 2 || query.trim().length < 2) return;
    try {
      const sl = await api.createShortlist(name.trim(), query.trim());
      toast.success(`Created “${sl.name}”`);
      setName(""); setQuery("");
      await refresh();
      open(sl.id);
    } catch (err) {
      toast.error(err.message);
    }
  }

  async function remove(id, e) {
    e.stopPropagation();
    try {
      await api.deleteShortlist(id);
      if (active?.id === id) setActive(null);
      await refresh();
    } catch (err) {
      toast.error(err.message);
    }
  }

  return (
    <div className="shortlists-view">
      <h2>Smart shortlists</h2>
      <p className="muted">Named, query-driven candidate lists ranked by skills, score and similarity.</p>

      <form className="shortlist-form" onSubmit={create}>
        <Field label="Name">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Backend Engineers" />
        </Field>
        <Field label="Query">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="fastapi docker postgresql backend" />
        </Field>
        <Button variant="primary" disabled={name.trim().length < 2 || query.trim().length < 2}>Create</Button>
      </form>

      {loading ? (
        <Spinner label="Loading shortlists…" />
      ) : lists.length === 0 ? (
        <EmptyState title="No shortlists yet" hint="Create one above (e.g. “Data Engineers”)." />
      ) : (
        <div className="shortlist-pills">
          {lists.map((l) => (
            <button
              key={l.id}
              className={`job-pill ${active?.id === l.id ? "active" : ""}`}
              onClick={() => open(l.id)}
            >
              <strong>{l.name}</strong>
              <span className="muted small">{l.query}</span>
              <span className="pill-del" onClick={(e) => remove(l.id, e)} role="button" aria-label="Delete">✕</span>
            </button>
          ))}
        </div>
      )}

      {generating && <Spinner label="Generating ranking…" />}
      {active && !generating && (
        <div className="result-list">
          <h3>{active.name} <span className="muted small">— {active.count} candidate(s)</span></h3>
          {active.results.length === 0
            ? <EmptyState title="No candidates" hint="Screen candidates to populate this shortlist." />
            : active.results.map((r) => <CandidateResultCard key={r.evaluation_id} result={r} />)}
        </div>
      )}
    </div>
  );
}
