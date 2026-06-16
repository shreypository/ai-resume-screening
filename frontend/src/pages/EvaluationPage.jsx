import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client.js";
import EvaluationContent from "../components/EvaluationContent.jsx";
import { EmptyState, Spinner } from "../components/ui.jsx";

export default function EvaluationPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    api
      .getEvaluation(id)
      .then((d) => active && setData(d))
      .catch((err) => {
        if (!active) return;
        // 401 redirect is handled globally; show 404 / others inline.
        if (err instanceof ApiError && err.status === 404) setError("not_found");
        else setError(err.message || "Could not load evaluation");
      });
    return () => {
      active = false;
    };
  }, [id]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand" onClick={() => navigate("/dashboard")} role="button" tabIndex={0}>
          <span className="logo">◈</span> Resume Screening Assistant
        </div>
        <button className="btn btn-ghost" onClick={() => navigate(-1)}>← Back</button>
      </header>

      <div className="page-narrow">
        {!data && !error && <Spinner label="Loading evaluation…" />}
        {error === "not_found" && (
          <EmptyState
            title="Evaluation not found"
            hint="It may not exist, or you don't have access to it."
            action={<button className="btn btn-primary" onClick={() => navigate("/dashboard")}>Back to dashboard</button>}
          />
        )}
        {error && error !== "not_found" && <div className="form-error" role="alert">{error}</div>}
        {data && <div className="detail-card"><EvaluationContent data={data} /></div>}
      </div>
    </div>
  );
}
