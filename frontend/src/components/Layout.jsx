import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import JobForm from "./JobForm.jsx";
import { Spinner } from "./ui.jsx";

export default function Layout() {
  const { currentUser, isAdmin, logout } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();

  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setJobs(await api.listJobs());
    } catch (err) {
      // 401 is handled globally (redirect); only surface real errors.
      if (!(err instanceof ApiError) || err.status !== 401) {
        toast.error(err.message || "Could not load roles");
      }
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  function onCreated(job) {
    refresh();
    toast.success(`Created “${job.title}”`);
    navigate(`/jobs/${job.id}`);
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand" onClick={() => navigate("/dashboard")} role="button" tabIndex={0}>
          <span className="logo">◈</span> Resume Screening Assistant
        </div>
        <div className="topbar-right">
          <span className="muted small">{currentUser?.email}</span>
          <button className="btn btn-ghost" onClick={logout}>Log out</button>
        </div>
      </header>

      <main className="layout">
        <aside className="sidebar">
          <h3>Talent Pool</h3>
          <nav className="pool-nav">
            <NavLink to="/search" className={({ isActive }) => `pool-link ${isActive ? "active" : ""}`}>
              🔍 Semantic Search
            </NavLink>
            <NavLink to="/chat" className={({ isActive }) => `pool-link ${isActive ? "active" : ""}`}>
              💬 Pool Assistant
            </NavLink>
            <NavLink to="/shortlists" className={({ isActive }) => `pool-link ${isActive ? "active" : ""}`}>
              ★ Smart Shortlists
            </NavLink>
            {isAdmin && (
              <NavLink to="/admin" className={({ isActive }) => `pool-link ${isActive ? "active" : ""}`}>
                ⚙ Admin Console
              </NavLink>
            )}
          </nav>

          <h3>Open Roles</h3>
          {loading && <Spinner label="Loading roles…" />}
          {!loading && jobs.length === 0 && (
            <p className="muted small">No roles yet — create your first below.</p>
          )}
          <nav className="job-list">
            {jobs.map((j) => (
              <NavLink
                key={j.id}
                to={`/jobs/${j.id}`}
                className={({ isActive }) => `job-pill ${isActive ? "active" : ""}`}
              >
                <strong>{j.title}</strong>
                <span className="muted">{j.seniority} · {j.min_years}+ yrs</span>
              </NavLink>
            ))}
          </nav>
          <JobForm onCreated={onCreated} />
        </aside>

        <section className="content">
          <Outlet context={{ refreshJobs: refresh }} />
        </section>
      </main>
    </div>
  );
}
