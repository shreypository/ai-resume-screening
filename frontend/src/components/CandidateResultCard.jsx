import React from "react";
import { useNavigate } from "react-router-dom";

const recColor = { advance: "rec-advance", hold: "rec-hold", reject: "rec-reject" };

/** A retrieval result: name, score, similarity, why-matched. Reused by
 * semantic search and smart shortlists. */
export default function CandidateResultCard({ result }) {
  const navigate = useNavigate();
  const exp = result.explanation;
  const sim = result.similarity ?? exp?.similarity;

  return (
    <div
      className="result-card"
      role="button"
      tabIndex={0}
      onClick={() => navigate(`/evaluations/${result.evaluation_id}`)}
      onKeyDown={(e) => e.key === "Enter" && navigate(`/evaluations/${result.evaluation_id}`)}
    >
      <div className="result-head">
        <strong>{result.name}</strong>
        <div className="result-badges">
          {result.score != null && <span className="score-pill">{result.score}/100</span>}
          {result.recommendation && (
            <span className={`rec ${recColor[result.recommendation]}`}>{result.recommendation}</span>
          )}
          {sim != null && <span className="sim-pill" title="similarity">◎ {sim.toFixed(2)}</span>}
        </div>
      </div>

      {result.combined_score != null && (
        <div className="combined-bar" title="combined ranking score">
          <div className="combined-fill" style={{ width: `${Math.round(result.combined_score * 100)}%` }} />
          <span className="combined-val">{(result.combined_score * 100).toFixed(0)}</span>
        </div>
      )}

      {!!(result.matched_skills || []).length && (
        <div className="chips">
          {result.matched_skills.slice(0, 8).map((s) => (
            <span key={s} className="chip chip-good">{s}</span>
          ))}
        </div>
      )}

      {exp?.reasons?.length > 0 && (
        <div className="why">
          <span className="why-label">Matched because:</span>
          <ul>{exp.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </div>
      )}

      {!!(result.shared_skills || []).length && (
        <div className="why">
          <span className="why-label">Shared skills:</span>
          <div className="chips">
            {result.shared_skills.map((s) => <span key={s} className="chip">{s}</span>)}
          </div>
        </div>
      )}
    </div>
  );
}
