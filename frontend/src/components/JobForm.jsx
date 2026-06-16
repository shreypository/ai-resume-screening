import React, { useState } from "react";
import { api } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import { Button, Field, FormError } from "./ui.jsx";

const EMPTY = { title: "", description: "", required_skills: "", min_years: 0, seniority: "mid" };

export default function JobForm({ onCreated }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  function validate() {
    const e = {};
    if (form.title.trim().length < 2) e.title = "Title must be at least 2 characters";
    if (form.description.trim().length < 10) e.description = "Description must be at least 10 characters";
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    setFormError("");
    if (!validate()) return;
    setBusy(true);
    try {
      const job = await api.createJob({
        title: form.title.trim(),
        description: form.description.trim(),
        min_years: Number(form.min_years) || 0,
        seniority: form.seniority,
        required_skills: form.required_skills.split(",").map((s) => s.trim()).filter(Boolean),
      });
      setForm(EMPTY);
      setErrors({});
      setOpen(false);
      onCreated(job);
    } catch (err) {
      setFormError(err.message || "Could not create the role");
      toast.error("Could not create the role");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return <button className="add-job" onClick={() => setOpen(true)}>+ New role</button>;
  }

  return (
    <form className="job-form" onSubmit={submit} noValidate>
      <FormError message={formError} />
      <Field error={errors.title}>
        <input placeholder="Job title" value={form.title} onChange={set("title")} />
      </Field>
      <Field error={errors.description}>
        <textarea placeholder="Description / responsibilities" rows={3}
          value={form.description} onChange={set("description")} />
      </Field>
      <input placeholder="Required skills (comma separated)"
        value={form.required_skills} onChange={set("required_skills")} />
      <div className="row">
        <input type="number" min="0" placeholder="Min yrs"
          value={form.min_years} onChange={set("min_years")} />
        <select value={form.seniority} onChange={set("seniority")}>
          <option value="junior">junior</option>
          <option value="mid">mid</option>
          <option value="senior">senior</option>
          <option value="lead">lead</option>
        </select>
      </div>
      <div className="row">
        <Button type="submit" variant="primary" busy={busy}>Create</Button>
        <Button type="button" variant="ghost" onClick={() => { setOpen(false); setErrors({}); setFormError(""); }}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
