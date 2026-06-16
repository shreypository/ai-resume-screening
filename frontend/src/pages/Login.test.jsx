import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeJwt } from "../test/helpers.js";

vi.mock("../api/client.js", () => ({
  api: { auth: { login: vi.fn(), register: vi.fn() } },
  setAuthToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  ApiError: class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.status = status;
    }
  },
}));

import { api, ApiError } from "../api/client.js";
import { AuthProvider } from "../context/AuthContext.jsx";
import Login from "./Login.jsx";

function renderLogin() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={["/login"]}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/dashboard" element={<div>DASHBOARD</div>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  );
}

const type = (label, value) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("Login page", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it("shows validation errors for empty fields", async () => {
    renderLogin();
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText("Email is required")).toBeInTheDocument();
    expect(screen.getByText("Password is required")).toBeInTheDocument();
    expect(api.auth.login).not.toHaveBeenCalled();
  });

  it("rejects an invalid email format", async () => {
    renderLogin();
    type("Email", "not-an-email");
    type("Password", "password123");
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText("Enter a valid email")).toBeInTheDocument();
    expect(api.auth.login).not.toHaveBeenCalled();
  });

  it("logs in and navigates to the dashboard on success", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt() });
    renderLogin();
    type("Email", "rec@example.com");
    type("Password", "password123");
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(screen.getByText("DASHBOARD")).toBeInTheDocument());
    expect(api.auth.login).toHaveBeenCalledWith("rec@example.com", "password123");
  });

  it("shows a friendly error on bad credentials", async () => {
    api.auth.login.mockRejectedValue(new ApiError("nope", 401));
    renderLogin();
    type("Email", "rec@example.com");
    type("Password", "wrongpass");
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByText("Invalid email or password.")).toBeInTheDocument();
  });
});
