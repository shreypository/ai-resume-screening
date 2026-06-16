import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { Button, Field, FormError } from "../components/ui.jsx";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [form, setForm] = useState({ full_name: "", email: "", password: "", confirm: "" });
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  function validate() {
    const e = {};
    if (!form.full_name.trim()) e.full_name = "Full name is required";
    if (!form.email.trim()) e.email = "Email is required";
    else if (!EMAIL_RE.test(form.email)) e.email = "Enter a valid email";
    if (!form.password) e.password = "Password is required";
    else if (form.password.length < 8) e.password = "At least 8 characters";
    if (form.confirm !== form.password) e.confirm = "Passwords do not match";
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    setFormError("");
    if (!validate()) return;
    setBusy(true);
    try {
      await register({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setFormError(
        err.status === 409 ? "An account with that email already exists." : err.message
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <form className="auth-card" onSubmit={submit} noValidate>
        <div className="auth-brand"><span className="logo">◈</span> Resume Screening</div>
        <h1>Create your account</h1>
        <p className="muted">Start screening candidates in minutes.</p>

        <FormError message={formError} />

        <Field label="Full name" htmlFor="full_name" error={errors.full_name}>
          <input id="full_name" value={form.full_name} onChange={set("full_name")}
            placeholder="Jane Recruiter" autoComplete="name" />
        </Field>

        <Field label="Email" htmlFor="email" error={errors.email}>
          <input id="email" type="email" value={form.email} onChange={set("email")}
            placeholder="you@company.com" autoComplete="email" />
        </Field>

        <Field label="Password" htmlFor="password" error={errors.password}>
          <input id="password" type="password" value={form.password} onChange={set("password")}
            placeholder="At least 8 characters" autoComplete="new-password" />
        </Field>

        <Field label="Confirm password" htmlFor="confirm" error={errors.confirm}>
          <input id="confirm" type="password" value={form.confirm} onChange={set("confirm")}
            placeholder="Re-enter password" autoComplete="new-password" />
        </Field>

        <Button type="submit" variant="primary" busy={busy} className="block">
          Create account
        </Button>

        <p className="auth-alt muted">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </form>
    </div>
  );
}
