import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeJwt } from "../test/helpers.js";

vi.mock("../api/client.js", () => ({
  api: { auth: { login: vi.fn(), register: vi.fn() } },
  setAuthToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

import { AuthProvider } from "../context/AuthContext.jsx";
import ProtectedRoute from "./ProtectedRoute.jsx";

function renderApp() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={["/secret"]}>
        <Routes>
          <Route element={<ProtectedRoute />}>
            <Route path="/secret" element={<div>SECRET AREA</div>} />
          </Route>
          <Route path="/login" element={<div>LOGIN PAGE</div>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  );
}

describe("ProtectedRoute", () => {
  beforeEach(() => localStorage.clear());

  it("redirects unauthenticated users to /login", () => {
    renderApp();
    expect(screen.getByText("LOGIN PAGE")).toBeInTheDocument();
    expect(screen.queryByText("SECRET AREA")).not.toBeInTheDocument();
  });

  it("renders the protected content for authenticated users", () => {
    localStorage.setItem("token", makeJwt());
    renderApp();
    expect(screen.getByText("SECRET AREA")).toBeInTheDocument();
    expect(screen.queryByText("LOGIN PAGE")).not.toBeInTheDocument();
  });
});
