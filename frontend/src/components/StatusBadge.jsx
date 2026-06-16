import React from "react";

/**
 * Visual status indicator for an evaluation (Phase 7B, F2).
 *
 * Maps the backend lifecycle (queued → processing → completed/failed; legacy
 * "pending" is treated as queued) to a labelled pill with a state glyph:
 *   - queued/pending → "Queued"     (dot)
 *   - processing     → "Processing" (animated spinner)
 *   - completed      → "Completed"  (check)
 *   - failed         → "Failed"     (cross)
 */
const META = {
  pending: { label: "Queued", glyph: "•" },
  queued: { label: "Queued", glyph: "•" },
  processing: { label: "Processing", glyph: "spinner" },
  completed: { label: "Completed", glyph: "✓" },
  failed: { label: "Failed", glyph: "✕" },
};

export function StatusBadge({ status }) {
  const meta = META[status] || { label: status, glyph: "•" };
  return (
    <span className={`status st-${status}`} title={meta.label}>
      {meta.glyph === "spinner" ? (
        <span className="status-spinner" aria-hidden="true" />
      ) : (
        <span className="status-glyph" aria-hidden="true">{meta.glyph}</span>
      )}
      {meta.label}
    </span>
  );
}

export default StatusBadge;
