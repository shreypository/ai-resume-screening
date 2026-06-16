import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, setAuthToken, setUnauthorizedHandler } from "../api/client.js";

const AuthContext = createContext(null);

const TOKEN_KEY = "token";
const USER_KEY = "user";

/** Decode a JWT payload (no verification — just to read sub/exp client-side). */
function decodeJwt(token) {
  try {
    const payload = token.split(".")[1];
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(json);
  } catch {
    return null;
  }
}

function isExpired(token) {
  const p = decodeJwt(token);
  return p?.exp ? p.exp * 1000 <= Date.now() : false;
}

function readStoredToken() {
  try {
    const t = localStorage.getItem(TOKEN_KEY);
    if (t && isExpired(t)) {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
      return null;
    }
    return t;
  } catch {
    return null;
  }
}

function readStoredUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || "null");
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(readStoredToken);
  const [currentUser, setCurrentUser] = useState(readStoredUser);

  // Keep the API client's token in sync (also handles initial mount).
  useEffect(() => {
    setAuthToken(token);
  }, [token]);

  const logout = useCallback(() => {
    // Best-effort server-side audit of the logout; the client logs out either way.
    try {
      if (typeof api.auth?.logout === "function") api.auth.logout().catch(() => {});
    } catch {
      /* ignore */
    }
    try {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
    } catch {
      /* ignore */
    }
    setToken(null);
    setCurrentUser(null);
    setAuthToken(null);
  }, []);

  // When any request gets a 401 (e.g. expired token), log out centrally.
  useEffect(() => {
    setUnauthorizedHandler(() => logout());
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  // Hydrate the full user (incl. is_admin) from the server when a token exists —
  // e.g. after a page refresh — so admin nav/routes resolve correctly.
  useEffect(() => {
    let cancelled = false;
    if (token && typeof api.auth?.me === "function") {
      api.auth
        .me()
        .then((u) => {
          if (cancelled || !u) return;
          setCurrentUser((prev) => {
            const merged = { ...(prev || {}), ...u };
            try {
              localStorage.setItem(USER_KEY, JSON.stringify(merged));
            } catch {
              /* ignore */
            }
            return merged;
          });
        })
        .catch(() => {
          /* ignore: 401 is handled globally, other errors are non-fatal here */
        });
    }
    return () => {
      cancelled = true;
    };
  }, [token]);

  const persist = useCallback((newToken, user) => {
    try {
      localStorage.setItem(TOKEN_KEY, newToken);
      localStorage.setItem(USER_KEY, JSON.stringify(user));
    } catch {
      /* ignore */
    }
    setAuthToken(newToken);
    setToken(newToken);
    setCurrentUser(user);
  }, []);

  const login = useCallback(
    async (email, password) => {
      const res = await api.auth.login(email, password);
      const payload = decodeJwt(res.access_token);
      persist(res.access_token, {
        id: payload?.sub || null,
        email,
        is_admin: !!res.is_admin,
      });
      return res;
    },
    [persist]
  );

  const register = useCallback(
    async ({ full_name, email, password }) => {
      await api.auth.register({ full_name, email, password });
      // Auto-login so the user lands in the app immediately.
      return login(email, password);
    },
    [login]
  );

  const value = useMemo(
    () => ({
      token,
      currentUser,
      isAuthenticated: !!token,
      isAdmin: !!currentUser?.is_admin,
      login,
      register,
      logout,
    }),
    [token, currentUser, login, register, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
