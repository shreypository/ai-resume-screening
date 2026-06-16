import React from "react";

export function Spinner({ label }) {
  return (
    <div className="spinner-wrap" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label && <span className="muted small">{label}</span>}
    </div>
  );
}

export function EmptyState({ title, hint, action }) {
  return (
    <div className="empty-state">
      <div className="empty-glyph" aria-hidden="true">◍</div>
      <h3>{title}</h3>
      {hint && <p className="muted">{hint}</p>}
      {action}
    </div>
  );
}

export function Button({ variant = "default", busy = false, children, className = "", disabled, ...rest }) {
  return (
    <button
      className={`btn btn-${variant} ${className}`}
      disabled={disabled || busy}
      {...rest}
    >
      {busy ? "…" : children}
    </button>
  );
}

export function Field({ label, error, htmlFor, children }) {
  return (
    <div className={`field ${error ? "field-error" : ""}`}>
      {label && <label htmlFor={htmlFor}>{label}</label>}
      {children}
      {error && <span className="field-msg" role="alert">{error}</span>}
    </div>
  );
}

export function FormError({ message }) {
  if (!message) return null;
  return <div className="form-error" role="alert">{message}</div>;
}
