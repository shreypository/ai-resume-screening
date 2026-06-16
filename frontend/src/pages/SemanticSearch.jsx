import React, { useState } from "react";
import { api, ApiError } from "../api/client.js";
import CandidateResultCard from "../components/CandidateResultCard.jsx";
import { Button, EmptyState, Spinner } from "../components/ui.jsx";

const EXAMPLES = [
  "FastAPI developer with Docker experience",
  "Machine learning engineer",
  "Candidate with leadership experience",
  "Data engineer with Spark and Kafka",
];

export default function SemanticSearch() {
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function run(query) {
    const term = (query ?? q).trim();
    if (!term) return;
    setQ(term);
    setLoading(true);
    setError("");
    try {
      setData(await api.searchCandidates(term, { limit: 20 }));
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="search-view">
      <h2>Semantic candidate search</h2>
      <p className="muted">Search your talent pool by meaning, not just keywords.</p>

      <form className="search-bar" onSubmit={(e) => { e.preventDefault(); run(); }}>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="e.g. FastAPI developer with Docker experience"
          aria-label="Search query"
        />
        <Button variant="primary" busy={loading} disabled={!q.trim()}>Search</Button>
      </form>

      <div className="chips example-chips">
        {EXAMPLES.map((ex) => (
          <button key={ex} className="chip chip-action" onClick={() => run(ex)}>{ex}</button>
        ))}
      </div>

      {error && <div className="form-error" role="alert">{error}</div>}
      {loading && <Spinner label="Searching…" />}

      {data && !loading && (
        data.results.length === 0 ? (
          <EmptyState title="No matches" hint="Try a different query, or screen more candidates." />
        ) : (
          <>
            <p className="muted small">{data.total} candidate(s) ranked for “{data.query}”</p>
            <div className="result-list">
              {data.results.map((r) => <CandidateResultCard key={r.evaluation_id} result={r} />)}
            </div>
          </>
        )
      )}
    </div>
  );
}
