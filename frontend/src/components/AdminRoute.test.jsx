import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeJwt } from "../test/helpers.js";

vi.mock("../api/client.js", () => ({
  api: { auth: { login: vi.fn(), register: vi.fn(), me: vi.fn(), logout: vi.fn() } },
  setAuthToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

import { api } from "../api/client.js";
import { AuthProvider } from "../context/AuthContext.jsx";
import { AdminRoute } from "./ProtectedRoute.jsx";

function renderApp() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={["/admin"]}>
        <Routes>
          <Route element={<AdminRoute />}>
            <Route path="/admin" element={<div>ADMIN CONSOLE</div>} />
          </Route>
          <Route path="/login" element={<div>LOGIN PAGE</div>} />
          <Route path="/dashboard" element={<div>DASHBOARD</div>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  );
}

describe("AdminRoute", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
    api.auth.me.mockResolvedValue(null); // don't override stored user in these tests
  });

  it("redirects unauthenticated users to /login", () => {
    renderApp();
    expect(screen.getByText("LOGIN PAGE")).toBeInTheDocument();
    expect(screen.queryByText("ADMIN CONSOLE")).not.toBeInTheDocument();
  });

  it("bounces authenticated non-admins to /dashboard", () => {
    localStorage.setItem("token", makeJwt());
    localStorage.setItem("user", JSON.stringify({ id: "u1", email: "rec@x.com", is_admin: false }));
    renderApp();
    expect(screen.getByText("DASHBOARD")).toBeInTheDocument();
    expect(screen.queryByText("ADMIN CONSOLE")).not.toBeInTheDocument();
  });

  it("renders admin content for admins", () => {
    localStorage.setItem("token", makeJwt());
    localStorage.setItem("user", JSON.stringify({ id: "a1", email: "admin@x.com", is_admin: true }));
    renderApp();
    expect(screen.getByText("ADMIN CONSOLE")).toBeInTheDocument();
  });
});
