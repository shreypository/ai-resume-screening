import React, { useState } from "react";
import CandidateChat from "./CandidateChat.jsx";
import SkillGap from "./SkillGap.jsx";
import SimilarCandidates from "./SimilarCandidates.jsx";

/** Presentational evaluation detail — shared by the drawer and the full page. */
export default function EvaluationContent({ data }) {
  const sd = data.score_detail || {};
  const bd = sd.breakdown || {};
  const ma = data.match_analysis || {};
  const report = data.report || {};
  const completed = data.status === "completed";
  const [tab, setTab] = useState("profile");

  return (
    <>
      <header className="drawer-head">
        <h2>{data.candidate_name}</h2>
        {data.candidate_email && <p className="muted">{data.candidate_email}</p>}
        {report.recommendation && (
          <span className={`rec rec-${report.recommendation}`}>{report.recommendation}</span>
        )}
      </header>

      {completed && (
        <nav className="tabs" role="tablist">
          <button className={`tab ${tab === "profile" ? "active" : ""}`}
            onClick={() => setTab("profile")}>Profile</button>
          <button className={`tab ${tab === "skillgap" ? "active" : ""}`}
            onClick={() => setTab("skillgap")}>Skill Gap</button>
          <button className={`tab ${tab === "similar" ? "active" : ""}`}
            onClick={() => setTab("similar")}>Similar</button>
          <button className={`tab ${tab === "chat" ? "active" : ""}`}
            onClick={() => setTab("chat")}>Chat</button>
        </nav>
      )}

      {completed && tab === "skillgap" && <SkillGap evaluationId={data.id} />}
      {completed && tab === "similar" && <SimilarCandidates evaluationId={data.id} />}
      {completed && tab === "chat" && <CandidateChat evaluationId={data.id} />}

      {(!completed || tab === "profile") && (
        <>
      {data.status === "failed" && (
        <div className="form-error" role="alert">
          Screening failed{data.error ? `: ${data.error}` : "."}
        </div>
      )}

      {report.headline && <p className="headline">{report.headline}</p>}
      {report.summary && <p className="summary">{report.summary}</p>}

      {data.score != null && (
        <section>
          <h4>Score breakdown — {data.score}/100</h4>
          <Bars bd={bd} />
          {sd.rationale && <p className="muted small">{sd.rationale}</p>}
        </section>
      )}

      <section className="two-col">
        <div>
          <h4>Matched skills</h4>
          <div className="chips">
            {(ma.matched_skills || []).map((s) => <span key={s} className="chip chip-good">{s}</span>)}
            {!(ma.matched_skills || []).length && <span className="muted small">—</span>}
          </div>
        </div>
        <div>
          <h4>Missing skills</h4>
          <div className="chips">
            {(ma.missing_skills || []).map((s) => <span key={s} className="chip chip-bad">{s}</span>)}
            {!(ma.missing_skills || []).length && <span className="muted small">—</span>}
          </div>
        </div>
      </section>

      {(ma.strengths?.length || ma.concerns?.length) && (
        <section className="two-col">
          <div><h4>Strengths</h4><ul>{(ma.strengths || []).map((s, i) => <li key={i}>{s}</li>)}</ul></div>
          <div><h4>Concerns</h4><ul>{(ma.concerns || []).map((s, i) => <li key={i}>{s}</li>)}</ul></div>
        </section>
      )}

      {!!(data.questions || []).length && (
        <section>
          <h4>Suggested interview questions</h4>
          {data.questions.map((q, i) => (
            <div key={i} className="qcard">
              <span className={`qcat qcat-${q.category}`}>{q.category}</span>
              <p className="qtext">{q.question}</p>
              {q.rationale && <p className="muted small">Why: {q.rationale}</p>}
              {q.what_good_looks_like && <p className="muted small">Strong answer: {q.what_good_looks_like}</p>}
            </div>
          ))}
        </section>
      )}
        </>
      )}
    </>
  );
}

function Bars({ bd }) {
  const dims = [
    ["Skills", bd.skills, 40], ["Experience", bd.experience, 30],
    ["Seniority", bd.seniority, 20], ["Education", bd.education, 10],
  ];
  return (
    <div className="bars">
      {dims.map(([label, val = 0, weight]) => (
        <div key={label} className="bar-row">
          <span className="bar-label">{label} <em>({weight}%)</em></span>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${val}%` }} /></div>
          <span className="bar-val">{val}</span>
        </div>
      ))}
    </div>
  );
}
