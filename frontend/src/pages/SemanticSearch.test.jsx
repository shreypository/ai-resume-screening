import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client.js", () => ({
  api: { searchCandidates: vi.fn() },
  ApiError: class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status; }
  },
}));

import { api } from "../api/client.js";
import SemanticSearch from "./SemanticSearch.jsx";

const renderView = () =>
  render(<MemoryRouter><SemanticSearch /></MemoryRouter>);

describe("SemanticSearch view", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders example query chips", () => {
    renderView();
    expect(screen.getByText("Machine learning engineer")).toBeInTheDocument();
    expect(screen.getByText(/Data engineer with Spark/)).toBeInTheDocument();
  });

  it("searches and renders ranked results with explanations", async () => {
    api.searchCandidates.mockResolvedValue({
      query: "fastapi docker",
      total: 1,
      results: [{
        evaluation_id: "e1",
        name: "Backend Bob",
        score: 88,
        matched_skills: ["FastAPI", "Docker"],
        similarity: 0.87,
        explanation: { reasons: ["FastAPI found", "Docker found"], similarity: 0.87 },
      }],
    });
    renderView();
    fireEvent.change(screen.getByLabelText("Search query"), {
      target: { value: "fastapi docker" },
    });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));

    await waitFor(() => expect(screen.getByText("Backend Bob")).toBeInTheDocument());
    expect(screen.getByText("FastAPI found")).toBeInTheDocument();
    expect(api.searchCandidates).toHaveBeenCalledWith("fastapi docker", { limit: 20 });
  });

  it("clicking an example chip triggers a search", async () => {
    api.searchCandidates.mockResolvedValue({ query: "x", total: 0, results: [] });
    renderView();
    fireEvent.click(screen.getByText("Machine learning engineer"));
    await waitFor(() =>
      expect(api.searchCandidates).toHaveBeenCalledWith("Machine learning engineer", { limit: 20 })
    );
    expect(await screen.findByText("No matches")).toBeInTheDocument();
  });
});
