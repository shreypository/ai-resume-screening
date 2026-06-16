import { useEffect, useRef } from "react";
import { openEventStream } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";

/**
 * Subscribe to the backend SSE stream (Phase 7B, F1) for the lifetime of the
 * component. Handlers are kept in a ref so changing them does not tear down and
 * re-open the connection; the stream is (re)opened only when the auth token
 * changes and closed on unmount. EventSource handles network reconnection.
 *
 * @param {object} handlers
 *   - onEvaluationCompleted(data)
 *   - onCandidateAdded(data)
 *   - onQueueStatus(data)
 */
export function useEventStream(handlers = {}) {
  const { token } = useAuth();
  const ref = useRef(handlers);
  ref.current = handlers;

  useEffect(() => {
    if (!token) return undefined;
    const es = openEventStream(token, {
      types: {
        "evaluation.completed": (d) => ref.current.onEvaluationCompleted?.(d),
        "candidate.added": (d) => ref.current.onCandidateAdded?.(d),
        "queue.status": (d) => ref.current.onQueueStatus?.(d),
      },
    });
    return () => {
      try {
        es?.close?.();
      } catch {
        /* ignore */
      }
    };
  }, [token]);
}
