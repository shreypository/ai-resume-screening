import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { Button, Field, FormError } from "../components/ui.jsx";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const dest = location.state?.from?.pathname || "/dashboard";

  const [form, setForm] = useState({ email: "", password: "" });
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  function validate() {
    const e = {};
    if (!form.email.trim()) e.email = "Email is required";
    else if (!EMAIL_RE.test(form.email)) e.email = "Enter a valid email";
    if (!form.password) e.password = "Password is required";
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    setFormError("");
    if (!validate()) return;
    setBusy(true);
    try {
      await login(form.email.trim(), form.password);
      navigate(dest, { replace: true });
    } catch (err) {
      setFormError(err.status === 401 ? "Invalid email or password." : err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <form className="auth-card" onSubmit={submit} noValidate>
        <div className="auth-brand"><span className="logo">◈</span> Resume Screening</div>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to your recruiter account.</p>

        <FormError message={formError} />

        <Field label="Email" htmlFor="email" error={errors.email}>
          <input id="email" type="email" autoComplete="email" value={form.email}
            onChange={set("email")} placeholder="you@company.com" />
        </Field>

        <Field label="Password" htmlFor="password" error={errors.password}>
          <input id="password" type="password" autoComplete="current-password"
            value={form.password} onChange={set("password")} placeholder="••••••••" />
        </Field>

        <Button type="submit" variant="primary" busy={busy} className="block">
          Sign in
        </Button>

        <p className="auth-alt muted">
          No account? <Link to="/register">Create one</Link>
        </p>
      </form>
    </div>
  );
}
