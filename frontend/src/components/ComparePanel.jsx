import React, { useEffect, useState } from "react";
import { api, ApiError } from "../api/client.js";
import { Spinner } from "./ui.jsx";

/** Side-by-side comparison of selected candidates (Phase 5, F1 + F4). */
export default function ComparePanel({ jobId, evaluationIds, onClose }) {
  const [data, setData] = useState(null);
  const [explanation, setExplanation] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setData(null);
    setExplanation(null);
    setError("");
    api
      .compareCandidates(jobId, evaluationIds)
      .then((d) => {
        if (!active) return;
        setData(d);
        // explain the top-1 vs top-2 ranking automatically
        if (d.ranking.length >= 2) {
          api
            .explainRanking(jobId, d.ranking[0].evaluation_id, d.ranking[1].evaluation_id)
            .then((e) => active && setExplanation(e))
            .catch(() => {});
        }
      })
      .catch((err) => {
        if (!active) return;
        if (!(err instanceof ApiError) || err.status !== 401) {
          setError(err.message || "Could not compare candidates");
        }
      });
    return () => { active = false; };
  }, [jobId, evaluationIds]);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer drawer-wide" onClick={(e) => e.stopPropagation()}>
        <button className="drawer-close" onClick={onClose} aria-label="Close">✕</button>
        <h2>Candidate comparison</h2>

        {error && <div className="form-error" role="alert">{error}</div>}
        {!data && !error && <Spinner label="Comparing candidates…" />}

        {data && data.count === 0 && (
          <p className="muted">None of the selected candidates have completed screening yet.</p>
        )}

        {data && data.count > 0 && (
          <>
            {data.recommendation && (
              <div className="reco-banner">
                <span className="reco-tag">Recommended</span>
                <strong>{data.recommendation.name}</strong>
                <span className="muted"> · {data.recommendation.score}/100</span>
                <ul>
                  {data.recommendation.reasons.map((r, i) => <li key={i}>{r}</li>)}
                </ul>
              </div>
            )}

            <table className="ranking compare-table">
              <thead>
                <tr><th>#</th><th>Candidate</th><th>Score</th><th>Matched</th><th>Top strength</th><th>Top concern</th></tr>
              </thead>
              <tbody>
                {data.comparison.map((c, i) => (
                  <tr key={c.evaluation_id}>
                    <td>{i + 1}</td>
                    <td><strong>{c.name}</strong></td>
                    <td>{c.score}</td>
                    <td>{c.matched_count}</td>
                    <td className="small">{c.top_strengths[0] || "—"}</td>
                    <td className="small">{c.top_concerns[0] || c.missing_skills[0] || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            {data.highlights.length > 0 && (
              <section>
                <h4>Standouts</h4>
                <ul className="standouts">
                  {data.highlights.map((h) => (
                    <li key={h.theme}><strong>{h.name}</strong> — {h.note}</li>
                  ))}
                </ul>
              </section>
            )}

            {data.common_missing_skills.length > 0 && (
              <section>
                <h4>Missing across all candidates</h4>
                <div className="chips">
                  {data.common_missing_skills.map((s) => (
                    <span key={s} className="chip chip-bad">{s}</span>
                  ))}
                </div>
              </section>
            )}

            {explanation && (
              <section className="explain">
                <h4>Why #{1} ranks above #{2}</h4>
                <p>{explanation.summary}</p>
                {explanation.score_deltas.length > 0 && (
                  <ul className="deltas">
                    {explanation.score_deltas.map((d) => (
                      <li key={d.dimension}>
                        <span className="dim">{d.dimension}</span>
                        <span className={d.delta > 0 ? "delta-pos" : "delta-neg"}>
                          {d.delta > 0 ? `+${d.delta}` : d.delta}
                        </span>
                        <span className="muted small"> ({d.higher} vs {d.lower})</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
