import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeJwt } from "../test/helpers.js";

// Mock the API client so no network is hit.
vi.mock("../api/client.js", () => ({
  api: {
    auth: { login: vi.fn(), register: vi.fn(), me: vi.fn(), logout: vi.fn() },
  },
  setAuthToken: vi.fn(),
  setUnauthorizedHandler: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

import { api, setAuthToken } from "../api/client.js";
import { AuthProvider, useAuth } from "./AuthContext.jsx";

const wrapper = ({ children }) => <AuthProvider>{children}</AuthProvider>;

describe("AuthContext", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
    // Default the Phase 7B endpoints to harmless resolved promises so the
    // hydrate/logout effects never reject in tests that don't care about them.
    api.auth.me.mockResolvedValue(null);
    api.auth.logout.mockResolvedValue(undefined);
  });

  it("starts unauthenticated with no stored token", () => {
    const { result } = renderHook(() => useAuth(), { wrapper });
    expect(result.current.isAuthenticated).toBe(false);
    expect(result.current.currentUser).toBeNull();
  });

  it("login() stores the token + user and flips isAuthenticated", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt({ sub: "u-42" }) });
    const { result } = renderHook(() => useAuth(), { wrapper });

    await act(async () => {
      await result.current.login("rec@example.com", "password123");
    });

    expect(api.auth.login).toHaveBeenCalledWith("rec@example.com", "password123");
    expect(result.current.isAuthenticated).toBe(true);
    expect(result.current.currentUser).toMatchObject({ id: "u-42", email: "rec@example.com" });
    expect(localStorage.getItem("token")).toBeTruthy();
    expect(setAuthToken).toHaveBeenCalled();
  });

  it("register() registers then auto-logs in", async () => {
    api.auth.register.mockResolvedValue({ id: "u1", email: "new@example.com" });
    api.auth.login.mockResolvedValue({ access_token: makeJwt({ sub: "u1" }) });
    const { result } = renderHook(() => useAuth(), { wrapper });

    await act(async () => {
      await result.current.register({ full_name: "New", email: "new@example.com", password: "password123" });
    });

    expect(api.auth.register).toHaveBeenCalled();
    expect(api.auth.login).toHaveBeenCalledWith("new@example.com", "password123");
    expect(result.current.isAuthenticated).toBe(true);
  });

  it("logout() clears token + user", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt() });
    const { result } = renderHook(() => useAuth(), { wrapper });
    await act(async () => { await result.current.login("a@b.com", "password123"); });

    act(() => result.current.logout());

    expect(result.current.isAuthenticated).toBe(false);
    expect(result.current.currentUser).toBeNull();
    expect(localStorage.getItem("token")).toBeNull();
  });

  it("persists the session across a refresh (re-mount)", () => {
    localStorage.setItem("token", makeJwt({ sub: "u-9" }));
    localStorage.setItem("user", JSON.stringify({ id: "u-9", email: "saved@example.com" }));

    const { result } = renderHook(() => useAuth(), { wrapper });
    expect(result.current.isAuthenticated).toBe(true);
    expect(result.current.currentUser.email).toBe("saved@example.com");
  });

  it("discards an expired token on load", () => {
    localStorage.setItem("token", makeJwt({ exp: Math.floor(Date.now() / 1000) - 10 }));
    const { result } = renderHook(() => useAuth(), { wrapper });
    expect(result.current.isAuthenticated).toBe(false);
    expect(localStorage.getItem("token")).toBeNull();
  });

  // --- Phase 7B: admin flag + server logout ---
  it("exposes isAdmin from the login response", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt({ sub: "a1" }), is_admin: true });
    const { result } = renderHook(() => useAuth(), { wrapper });

    await act(async () => {
      await result.current.login("admin@example.com", "password123");
    });

    expect(result.current.isAdmin).toBe(true);
    expect(result.current.currentUser).toMatchObject({ is_admin: true });
  });

  it("defaults isAdmin to false for a normal user", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt(), is_admin: false });
    const { result } = renderHook(() => useAuth(), { wrapper });
    await act(async () => { await result.current.login("a@b.com", "password123"); });
    expect(result.current.isAdmin).toBe(false);
  });

  it("logout() calls the server logout endpoint", async () => {
    api.auth.login.mockResolvedValue({ access_token: makeJwt() });
    const { result } = renderHook(() => useAuth(), { wrapper });
    await act(async () => { await result.current.login("a@b.com", "password123"); });

    act(() => result.current.logout());
    expect(api.auth.logout).toHaveBeenCalled();
    expect(result.current.isAuthenticated).toBe(false);
  });

  it("hydrates the admin flag from /auth/me on load", async () => {
    localStorage.setItem("token", makeJwt({ sub: "a1" }));
    localStorage.setItem("user", JSON.stringify({ id: "a1", email: "admin@example.com" }));
    api.auth.me.mockResolvedValue({ id: "a1", email: "admin@example.com", is_admin: true });

    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.isAdmin).toBe(true));
    expect(api.auth.me).toHaveBeenCalled();
  });
});
