import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Capture the openEventStream args; return a fake EventSource with a close spy.
const close = vi.fn();
let lastCall = null;
vi.mock("../api/client.js", () => ({
  openEventStream: vi.fn((token, opts) => {
    lastCall = { token, opts };
    return { close };
  }),
}));

// Control the auth token the hook reads.
let mockToken = "tok-123";
vi.mock("../context/AuthContext.jsx", () => ({
  useAuth: () => ({ token: mockToken }),
}));

import { openEventStream } from "../api/client.js";
import { useEventStream } from "./useEventStream.js";

function Harness({ handlers }) {
  useEventStream(handlers);
  return <div>ok</div>;
}

describe("useEventStream", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    lastCall = null;
    mockToken = "tok-123";
  });

  it("opens a stream with the auth token", () => {
    render(<Harness handlers={{}} />);
    expect(openEventStream).toHaveBeenCalledTimes(1);
    expect(lastCall.token).toBe("tok-123");
  });

  it("wires each event type to the matching handler", () => {
    const onEvaluationCompleted = vi.fn();
    const onCandidateAdded = vi.fn();
    const onQueueStatus = vi.fn();
    render(
      <Harness
        handlers={{ onEvaluationCompleted, onCandidateAdded, onQueueStatus }}
      />
    );
    const { types } = lastCall.opts;
    types["evaluation.completed"]({ status: "completed" });
    types["candidate.added"]({ candidate_id: "c1" });
    types["queue.status"]({ depth: 2 });
    expect(onEvaluationCompleted).toHaveBeenCalledWith({ status: "completed" });
    expect(onCandidateAdded).toHaveBeenCalledWith({ candidate_id: "c1" });
    expect(onQueueStatus).toHaveBeenCalledWith({ depth: 2 });
  });

  it("closes the stream on unmount", () => {
    const { unmount } = render(<Harness handlers={{}} />);
    unmount();
    expect(close).toHaveBeenCalled();
  });

  it("does not open a stream without a token", () => {
    mockToken = null;
    render(<Harness handlers={{}} />);
    expect(openEventStream).not.toHaveBeenCalled();
  });
});
