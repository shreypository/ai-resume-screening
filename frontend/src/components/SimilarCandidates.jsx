import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client.js";
import { Spinner } from "./ui.jsx";

/** "Most similar candidates" for one evaluation (Phase 6, F5). */
export default function SimilarCandidates({ evaluationId }) {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    api
      .similarCandidates(evaluationId, 6)
      .then((d) => active && setData(d))
      .catch((err) => {
        if (!active) return;
        if (!(err instanceof ApiError) || err.status !== 401) setError(err.message);
      });
    return () => { active = false; };
  }, [evaluationId]);

  if (error) return <div className="form-error" role="alert">{error}</div>;
  if (!data) return <Spinner label="Finding similar candidates…" />;
  if (!data.results.length) {
    return <p className="muted">No other candidates to compare against yet.</p>;
  }

  return (
    <section className="similar">
      <h4>Most similar candidates</h4>
      {data.results.map((c) => (
        <div
          key={c.evaluation_id}
          className="similar-row"
          role="button"
          tabIndex={0}
          onClick={() => navigate(`/evaluations/${c.evaluation_id}`)}
          onKeyDown={(e) => e.key === "Enter" && navigate(`/evaluations/${c.evaluation_id}`)}
        >
          <div>
            <strong>{c.name}</strong>
            {!!(c.shared_skills || []).length && (
              <div className="chips">
                {c.shared_skills.slice(0, 6).map((s) => <span key={s} className="chip">{s}</span>)}
              </div>
            )}
          </div>
          <span className="sim-pill">◎ {(c.similarity ?? 0).toFixed(2)}</span>
        </div>
      ))}
    </section>
  );
}
