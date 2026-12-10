import { useRef, useState, type KeyboardEvent } from "react";
import { Plus, RotateCcw, Send, Square } from "lucide-react";
import { askStream } from "../api/stream";
import { ApiError } from "../api/client";
import type { AskEvent, Citation, Hit } from "../api/types";
import { Markdown } from "../components/Markdown";
import { SourcePanel } from "../components/SourcePanel";
import { ToolCard, type ToolRun } from "../components/ToolCard";

const MAX_CHARS = 2000;
const SUGGESTIONS = [
  "What does the knowledge base say about refunds?",
  "What is 15% of 1,250?",
  "What is the weather in Berlin right now?",
];

interface Turn {
  id: number;
  question: string;
  status: "pending" | "done" | "error" | "stopped";
  grounded?: boolean;
  bestScore?: number;
  hits: Hit[];
  runs: ToolRun[];
  text: string;
  finalStatus?: "answered" | "not_found" | "error";
  citations: Citation[];
  errorText?: string;
}


type Open = { turnId: number; citation: Citation | null; hits: Hit[] };

// Pure reducer: one SSE event applied to one turn. Kept separate so it is easy to read and test.
export function applyEvent(turn: Turn, event: AskEvent): Turn {
  switch (event.type) {
    case "retrieval":
      return { ...turn, grounded: event.grounded, bestScore: event.best_score, hits: event.hits };
    case "tool_call":
      return { ...turn, runs: [...turn.runs, { call: event }] };
    case "tool_result": {
      // Attach the result to the most recent run with this name that has no result yet.
      const idx = findLastIndex(turn.runs, (r) => r.call.name === event.name && !r.result);
      if (idx === -1) return { ...turn, runs: [...turn.runs, { call: { type: "tool_call", id: "", name: event.name, arguments: {} }, result: event }] };
      const runs = turn.runs.map((r, i) => (i === idx ? { ...r, result: event } : r));
      return { ...turn, runs };
    }
    case "final":
      return { ...turn, status: "done", finalStatus: event.status, text: event.text, citations: event.citations };
  }
}

function findLastIndex<T>(items: T[], pred: (item: T) => boolean): number {
  for (let i = items.length - 1; i >= 0; i--) if (pred(items[i])) return i;
  return -1;
}

export function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<Open | null>(null);
  const nextId = useRef(1);
  const controller = useRef<AbortController | null>(null);

  function patch(id: number, change: (t: Turn) => Turn) {
    setTurns((all) => all.map((t) => (t.id === id ? change(t) : t)));
  }

  async function send(question: string, retryId?: number) {
    const q = question.trim();
    if (!q || busy) return;
    const id = retryId ?? nextId.current++;
    const fresh: Turn = { id, question: q, status: "pending", hits: [], runs: [], text: "", citations: [] };
    setTurns((all) => (retryId ? all.map((t) => (t.id === id ? fresh : t)) : [...all, fresh]));
    setDraft("");
    setBusy(true);
    const ac = new AbortController();
    controller.current = ac;
    try {
      await askStream(q, (event) => patch(id, (t) => applyEvent(t, event)), ac.signal);
      patch(id, (t) => (t.status === "pending" ? { ...t, status: "done" } : t));
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Something went wrong. Try again.";
      patch(id, (t) => ({ ...t, status: "error", errorText: message }));
    } finally {
      controller.current = null;
      setBusy(false);
    }
  }

  function stop() {
    controller.current?.abort();
    setTurns((all) => all.map((t) => (t.status === "pending" ? { ...t, status: "stopped" } : t)));
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send(draft);
    }
  }

  const tooLong = draft.length > MAX_CHARS;

  const activeOpen = open ? turns.find((t) => t.id === open.turnId) : undefined;

  return (
    <div className={"chat" + (open ? " chat--with-panel" : "")}>
      <div className="chat__main">
        <div className="chat__toolbar">
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => {
              setTurns([]);
              setOpen(null);
            }}
            disabled={busy || turns.length === 0}
          >
            <Plus size={14} aria-hidden="true" /> New chat
          </button>
        </div>

        <div className="chat__scroll" role="log" aria-live="polite">
          {turns.length === 0 && (
            <div className="chat__empty">
              <h2>Ask your documents</h2>
              <p className="muted">Answers come only from the knowledge base, with citations. Tools run when a question needs them.</p>
              <div className="suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s} type="button" className="suggestion" onClick={() => void send(s)}>
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {turns.map((t) => (
            <div key={t.id} className="turn">
              <div className="bubble bubble--user">{t.question}</div>
              <div className="bubble bubble--assistant">
                {t.runs.map((run, i) => (
                  <ToolCard key={(run.call.id || "run") + "-" + i} run={run} />
                ))}
                {t.status === "pending" && t.runs.length === 0 && <div className="typing">Thinking</div>}
                {t.status === "done" && t.finalStatus === "not_found" && <div className="not-found">{t.text}</div>}
                {t.status === "done" && t.finalStatus === "answered" && (
                  <Markdown text={t.text} onCite={(n) => setOpen({ turnId: t.id, citation: t.citations.find((c) => c.number === n) ?? null, hits: t.hits })} />
                )}
                {t.status === "done" && t.finalStatus === "error" && <div className="alert alert--error">{t.text}</div>}
                {t.status === "error" && (
                  <div className="alert alert--error" role="alert">
                    {t.errorText}
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => void send(t.question, t.id)} disabled={busy}>
                      <RotateCcw size={14} aria-hidden="true" /> Retry
                    </button>
                  </div>
                )}
                {t.status === "stopped" && <div className="muted">Stopped.</div>}
                {t.status === "done" && t.hits.length > 0 && (
                  <button type="button" className="sources-link" onClick={() => setOpen({ turnId: t.id, citation: null, hits: t.hits })}>
                    {t.hits.length} retrieved passage{t.hits.length === 1 ? "" : "s"}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            void send(draft);
          }}
        >
          <textarea
            className="composer__input"
            rows={2}
            placeholder="Ask a question about your documents"
            aria-label="Message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
            maxLength={MAX_CHARS + 200}
          />
          <div className="composer__foot">
            <span className={"composer__count" + (tooLong ? " composer__count--over" : "")}>
              {draft.length}/{MAX_CHARS}
            </span>
            {busy ? (
              <button type="button" className="btn btn--danger" onClick={stop} aria-label="Stop generating">
                <Square size={14} aria-hidden="true" /> Stop
              </button>
            ) : (
              <button type="submit" className="btn btn--primary" disabled={!draft.trim() || tooLong} aria-label="Send">
                <Send size={14} aria-hidden="true" /> Send
              </button>
            )}
          </div>
        </form>
      </div>

      {open && (
        <SourcePanel
          citation={open.citation}
          hits={activeOpen?.hits ?? open.hits}
          onClose={() => setOpen(null)}
        />
      )}
    </div>
  );
}
