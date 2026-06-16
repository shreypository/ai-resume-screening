import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge.jsx";

describe("StatusBadge", () => {
  it("labels each lifecycle state", () => {
    const { rerender } = render(<StatusBadge status="queued" />);
    expect(screen.getByText("Queued")).toBeInTheDocument();

    rerender(<StatusBadge status="processing" />);
    expect(screen.getByText("Processing")).toBeInTheDocument();

    rerender(<StatusBadge status="completed" />);
    expect(screen.getByText("Completed")).toBeInTheDocument();

    rerender(<StatusBadge status="failed" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });

  it("treats legacy 'pending' as queued", () => {
    render(<StatusBadge status="pending" />);
    expect(screen.getByText("Queued")).toBeInTheDocument();
  });

  it("applies a status-specific class", () => {
    const { container } = render(<StatusBadge status="completed" />);
    expect(container.querySelector(".st-completed")).toBeTruthy();
  });
});
