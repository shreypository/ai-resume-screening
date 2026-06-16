import React, { useEffect, useState } from "react";
import { api } from "../api/client.js";
import EvaluationContent from "./EvaluationContent.jsx";
import { Spinner } from "./ui.jsx";

/** Slide-over drawer that loads one evaluation by id. */
export default function EvaluationDetail({ id, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    api
      .getEvaluation(id)
      .then((d) => active && setData(d))
      .catch((err) => active && setError(err.message || "Could not load evaluation"));
    return () => {
      active = false;
    };
  }, [id]);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <button className="drawer-close" onClick={onClose} aria-label="Close">✕</button>
        {!data && !error && <Spinner label="Loading evaluation…" />}
        {error && <div className="form-error" role="alert">{error}</div>}
        {data && <EvaluationContent data={data} />}
      </div>
    </div>
  );
}
