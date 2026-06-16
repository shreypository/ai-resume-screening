import React, { useEffect, useState } from "react";
import { api, ApiError } from "../api/client.js";
import { Spinner } from "./ui.jsx";

/** Recruiter analytics + job insights for one job (Phase 5, F5 + F6). */
export default function Analytics({ jobId }) {
  const [analytics, setAnalytics] = useState(null);
  const [insights, setInsights] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setAnalytics(null);
    setInsights(null);
    setError("");
    Promise.all([api.getAnalytics(jobId), api.getInsights(jobId)])
      .then(([a, i]) => {
        if (!active) return;
        setAnalytics(a);
        setInsights(i);
      })
      .catch((err) => {
        if (!active) return;
        if (!(err instanceof ApiError) || err.status !== 401) {
          setError(err.message || "Could not load analytics");
        }
      });
    return () => { active = false; };
  }, [jobId]);

  if (error) return <div className="form-error" role="alert">{error}</div>;
  if (!analytics || !insights) return <Spinner label="Loading analytics…" />;

  if (analytics.total_candidates === 0) {
    return <p className="muted">No candidates yet — analytics appear once resumes are screened.</p>;
  }

  return (
    <div className="analytics">
      <div className="cards">
        <Card label="Candidates" value={analytics.total_candidates} />
        <Card label="Average score" value={analytics.average_score} />
        <Card label="Highest" value={analytics.highest_score ?? "—"} tone="good" />
        <Card label="Lowest" value={analytics.lowest_score ?? "—"} tone="bad" />
        <Card label="Advance" value={`${analytics.advance_rate}%`} tone="good" />
        <Card label="Hold" value={`${analytics.hold_rate}%`} tone="warn" />
        <Card label="Reject" value={`${analytics.reject_rate}%`} tone="bad" />
      </div>

      <div className="two-col">
        <SkillList title="Top candidate skills" items={analytics.top_skills} good />
        <SkillList title="Most missing skills" items={analytics.most_missing_skills} />
      </div>

      <div className="two-col">
        <div>
          <h4>Score distribution</h4>
          <div className="dist">
            {insights.score_distribution.map((b) => (
              <div key={b.band} className="dist-row">
                <span className="dist-label">{b.band}</span>
                <div className="dist-track">
                  <div
                    className="dist-fill"
                    style={{ width: `${pct(b.count, insights.scored_candidates)}%` }}
                  />
                </div>
                <span className="dist-val">{b.count}</span>
              </div>
            ))}
          </div>
        </div>
        <div>
          <h4>Skill shortages</h4>
          {insights.skill_shortages.length === 0 ? (
            <p className="muted small">No required-skill shortages — good pool coverage.</p>
          ) : (
            <ul className="shortages">
              {insights.skill_shortages.map((s) => (
                <li key={s.skill}>
                  <span className="chip chip-bad">{s.skill}</span>
                  <span className="muted small"> {s.coverage_pct}% of candidates cover this</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

const pct = (n, total) => (total ? Math.round((100 * n) / total) : 0);

function Card({ label, value, tone }) {
  return (
    <div className={`stat-card ${tone ? `tone-${tone}` : ""}`}>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

function SkillList({ title, items, good }) {
  return (
    <div>
      <h4>{title}</h4>
      <div className="chips">
        {items.length === 0 && <span className="muted small">—</span>}
        {items.map((it) => (
          <span key={it.skill} className={`chip ${good ? "chip-good" : "chip-bad"}`}>
            {it.skill} <em className="count">{it.count}</em>
          </span>
        ))}
      </div>
    </div>
  );
}
