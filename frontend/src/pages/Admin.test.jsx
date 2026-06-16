import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client.js", () => ({
  api: {
    admin: { metrics: vi.fn(), auditLogs: vi.fn(), health: vi.fn() },
    getReady: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status; }
  },
}));

vi.mock("../context/ToastContext.jsx", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn(), info: vi.fn() }),
}));

import { api } from "../api/client.js";
import Admin from "./Admin.jsx";

const METRICS = {
  totals: { users: 5, jobs: 3, candidates: 12, evaluations: 12 },
  activity: { uploads: 12, evaluations_processed: 10, search_requests: 7, chat_requests: 4 },
  performance: { avg_processing_seconds: 1.25, last_processing_seconds: 0.8, evaluations_timed: 10 },
  cache: { hits: 8, misses: 2, hit_rate: 0.8 },
  queue: { depth: 1 },
  active_users: 2,
};

const READY = {
  ready: true,
  checks: [
    { name: "database", healthy: true, detail: "connected" },
    { name: "storage", healthy: true, detail: "local" },
    { name: "queue", healthy: true, detail: "memory depth=1" },
    { name: "vector_system", healthy: true, detail: "mock dim=256" },
  ],
};

const AUDIT = {
  total: 2,
  limit: 25,
  offset: 0,
  logs: [
    {
      id: "l1", timestamp: "2026-06-16T07:00:00Z", user_email: "rec@x.com",
      action: "login", resource: "auth", resource_id: null, ip: "1.2.3.4",
    },
    {
      id: "l2", timestamp: "2026-06-16T07:01:00Z", user_email: "rec@x.com",
      action: "resume.uploaded", resource: "evaluation", resource_id: "abcdef12", ip: "1.2.3.4",
    },
  ],
};

describe("Admin console", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.admin.metrics.mockResolvedValue(METRICS);
    api.getReady.mockResolvedValue(READY);
    api.admin.auditLogs.mockResolvedValue(AUDIT);
  });

  it("renders metric cards from the metrics API", async () => {
    render(<Admin />);
    expect(await screen.findByText("Total Users")).toBeInTheDocument();
    expect(screen.getByText("Total Candidates")).toBeInTheDocument();
    expect(screen.getByText("Search Requests")).toBeInTheDocument();
    expect(screen.getByText("Queue Depth")).toBeInTheDocument();
    // hit rate rendered as a percentage
    expect(screen.getByText("80%")).toBeInTheDocument();
  });

  it("renders system health checks with labels", async () => {
    render(<Admin />);
    expect(await screen.findByText("Database")).toBeInTheDocument();
    expect(screen.getByText("Vector System")).toBeInTheDocument();
    expect(screen.getByText("All systems operational")).toBeInTheDocument();
  });

  it("renders the audit log table", async () => {
    render(<Admin />);
    expect(await screen.findByText("login")).toBeInTheDocument();
    expect(screen.getByText("resume.uploaded")).toBeInTheDocument();
    expect(screen.getByText(/Page 1 of 1/)).toBeInTheDocument();
  });

  it("filters audit logs by action", async () => {
    render(<Admin />);
    await screen.findByText("login");
    fireEvent.change(screen.getByLabelText("Filter by action"), {
      target: { value: "login" },
    });
    await waitFor(() =>
      expect(api.admin.auditLogs).toHaveBeenLastCalledWith(
        expect.objectContaining({ action: "login", offset: 0 })
      )
    );
  });

  it("shows a degraded banner when readiness fails", async () => {
    api.getReady.mockResolvedValue({ ready: false, checks: READY.checks });
    render(<Admin />);
    expect(await screen.findByText("Degraded")).toBeInTheDocument();
  });
});
