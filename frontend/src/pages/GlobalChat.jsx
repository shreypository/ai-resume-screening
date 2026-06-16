import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client.js";

const SUGGESTIONS = [
  "Which candidates know Kafka?",
  "Who has the strongest backend experience?",
  "Which candidates are suitable for Data Engineer roles?",
];

/** Retrieval-augmented chat across the whole talent pool (Phase 6, F4). */
export default function GlobalChat() {
  const navigate = useNavigate();
  const [turns, setTurns] = useState([]); // {question, answer, retrieved}
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef();

  async function ask(question) {
    const q = (question ?? draft).trim();
    if (!q || sending) return;
    setSending(true);
    setError("");
    setDraft("");
    try {
      const res = await api.globalChat(q);
      setTurns((t) => [...t, res]);
      setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth" }), 0);
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) setError(err.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="globalchat">
      <h2>Talent-pool assistant</h2>
      <p className="muted">Ask questions across all your screened candidates.</p>

      {turns.length === 0 && (
        <div className="chips chat-suggest">
          {SUGGESTIONS.map((s) => (
            <button key={s} className="chip chip-action" onClick={() => ask(s)} disabled={sending}>{s}</button>
          ))}
        </div>
      )}

      <div className="gc-log">
        {turns.map((t, i) => (
          <div key={i} className="gc-turn">
            <div className="bubble bubble-user">{t.question}</div>
            <div className="bubble bubble-assistant">{t.answer}</div>
            {!!(t.retrieved || []).length && (
              <div className="gc-retrieved">
                <span className="muted small">Retrieved:</span>
                {t.retrieved.slice(0, 6).map((c) => (
                  <button
                    key={c.evaluation_id}
                    className="chip chip-action"
                    onClick={() => navigate(`/evaluations/${c.evaluation_id}`)}
                  >
                    {c.name} ◎{(c.similarity ?? 0).toFixed(2)}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {sending && <div className="bubble bubble-assistant muted">…searching the talent pool</div>}
        <div ref={endRef} />
      </div>

      {error && <div className="form-error" role="alert">{error}</div>}
      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Ask about your candidates…"
          disabled={sending}
          aria-label="Talent pool question"
        />
        <button className="btn btn-primary" disabled={sending || !draft.trim()}>Ask</button>
      </form>
    </div>
  );
}
