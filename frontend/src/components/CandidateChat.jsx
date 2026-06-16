import React, { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client.js";
import { Spinner } from "./ui.jsx";

const SUGGESTIONS = [
  "Summarize this resume in 30 seconds.",
  "What leadership experience does this candidate have?",
  "What projects demonstrate backend engineering?",
  "What concerns would you have hiring this candidate?",
  "Would this candidate succeed in this role?",
];

/** Recruiter ↔ assistant chat about one candidate (Phase 5, F2). */
export default function CandidateChat({ evaluationId }) {
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const endRef = useRef();

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getChat(evaluationId)
      .then((m) => active && setMessages(m))
      .catch((err) => {
        if (!active) return;
        if (!(err instanceof ApiError) || err.status !== 401) setError(err.message);
      })
      .finally(() => active && setLoading(false));
    return () => { active = false; };
  }, [evaluationId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send(question) {
    const q = (question ?? draft).trim();
    if (!q || sending) return;
    setSending(true);
    setError("");
    // optimistic echo of the question
    const optimistic = { id: `tmp-${Date.now()}`, role: "user", content: q };
    setMessages((m) => [...m, optimistic]);
    setDraft("");
    try {
      const turn = await api.askChat(evaluationId, q);
      setMessages((m) => [
        ...m.filter((x) => x.id !== optimistic.id),
        turn.question,
        turn.answer,
      ]);
    } catch (err) {
      setMessages((m) => m.filter((x) => x.id !== optimistic.id));
      setError(err.message || "Could not get an answer");
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="chat">
      <h4>Ask about this candidate</h4>
      {loading ? (
        <Spinner label="Loading chat…" />
      ) : (
        <>
          {messages.length === 0 && (
            <div className="chat-suggest">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="chip chip-action" onClick={() => send(s)} disabled={sending}>
                  {s}
                </button>
              ))}
            </div>
          )}
          <div className="chat-log">
            {messages.map((m) => (
              <div key={m.id} className={`bubble bubble-${m.role}`}>
                {m.content}
              </div>
            ))}
            {sending && <div className="bubble bubble-assistant muted">…thinking</div>}
            <div ref={endRef} />
          </div>
        </>
      )}
      {error && <div className="form-error" role="alert">{error}</div>}
      <form
        className="chat-input"
        onSubmit={(e) => { e.preventDefault(); send(); }}
      >
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Ask a question about this candidate…"
          disabled={sending}
          aria-label="Chat question"
        />
        <button className="btn btn-primary" disabled={sending || !draft.trim()}>Send</button>
      </form>
    </section>
  );
}
