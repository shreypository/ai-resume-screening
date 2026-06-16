import React from "react";
import { EmptyState } from "../components/ui.jsx";

export default function Dashboard() {
  return (
    <EmptyState
      title="Select or create a role"
      hint="Create a job in the sidebar, upload candidate resumes, and the agent pipeline parses, matches, scores, and ranks them automatically."
    />
  );
}
