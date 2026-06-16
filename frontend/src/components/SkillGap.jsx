import React, { useEffect, useState } from "react";
import { api, ApiError } from "../api/client.js";
import { Spinner } from "./ui.jsx";

/** Skill-gap analysis with learning paths for one candidate (Phase 5, F3). */
export default function SkillGap({ evaluationId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    api
      .getSkillGap(evaluationId)
      .then((d) => active && setData(d))
      .catch((err) => {
        if (!active) return;
        if (!(err instanceof ApiError) || err.status !== 401) setError(err.message);
      });
    return () => { active = false; };
  }, [evaluationId]);

  if (error) return <div className="form-error" role="alert">{error}</div>;
  if (!data) return <Spinner label="Analyzing skill gaps…" />;

  return (
    <section className="skillgap">
      <h4>Skill gap analysis</h4>
      {data.ready_now ? (
        <p className="chip chip-good">No missing required skills — ready now</p>
      ) : (
        <p className="muted small">
          Overall ramp-up difficulty: <span className={`diff diff-${data.overall_gap_difficulty}`}>
            {data.overall_gap_difficulty}
          </span>
        </p>
      )}

      {data.transferable_skills?.length > 0 && (
        <div>
          <h5>Transferable skills</h5>
          <div className="chips">
            {data.transferable_skills.map((s) => <span key={s} className="chip">{s}</span>)}
          </div>
        </div>
      )}

      {data.learning_recommendations.map((lp) => (
        <div key={lp.skill} className="learn-card">
          <div className="learn-head">
            <strong>{lp.skill}</strong>
            <span className={`diff diff-${lp.difficulty}`}>{lp.difficulty}</span>
          </div>
          <ol className="learn-steps">
            {lp.steps.map((step, i) => <li key={i}>{step}</li>)}
          </ol>
        </div>
      ))}
    </section>
  );
}
