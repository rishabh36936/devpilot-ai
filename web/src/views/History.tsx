import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { HistoryItem } from "../api/types";
import type { ViewId } from "../App";
import { Empty, ErrorBox, Loading } from "../components/States";

interface HistoryProps {
  onNavigate: (view: ViewId) => void;
}

// Persisted questions, newest first. Each row is a record written by the backend when a question finished.
export function History({ onNavigate }: HistoryProps) {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    api
      .history(200)
      .then((r) => setItems(r.items))
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!items) return <Loading label="Loading history" />;
  if (items.length === 0) {
    return (
      <Empty title="No questions yet" hint="Ask a question in Chat and it appears here." />
    );
  }

  return (
    <div className="page">
      <div className="section-head">
        <p className="muted">{items.length} question{items.length === 1 ? "" : "s"} recorded</p>
        <button type="button" className="btn btn--ghost" onClick={() => onNavigate("chat")}>
          Ask another
        </button>
      </div>
      <ul className="list">
        {items.map((item, i) => (
          <li key={item.ts + i} className="card history-row">
            <button type="button" className="history-row__head" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
              <span className="list__main">{item.question}</span>
              <span className={"pill pill--" + item.status}>{item.status.replace("_", " ")}</span>
            </button>
            <div className="muted history-row__meta">
              {new Date(item.ts).toLocaleString()}
              {item.latency_ms !== undefined && " · " + item.latency_ms + " ms"}
              {item.citations !== undefined && " · " + item.citations + " citation(s)"}
              {item.tools_used && item.tools_used.length > 0 && " · tools: " + item.tools_used.join(", ")}
            </div>
            {open === i && item.answer && <div className="history-row__answer">{item.answer}</div>}
          </li>
        ))}
      </ul>
    </div>
  );
}
