import { useEffect, useState } from "react";
import { BookOpen, FileText, MessageSquare, Upload } from "lucide-react";
import { api } from "../api/client";
import type { HistoryItem, Stats } from "../api/types";
import type { ViewId } from "../App";
import { Empty, ErrorBox, Loading } from "../components/States";

interface OverviewProps {
  onNavigate: (view: ViewId) => void;
}

// Every number here comes from the backend. Nothing is seeded or estimated.
export function Overview({ onNavigate }: OverviewProps) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [recent, setRecent] = useState<HistoryItem[] | null>(null);
  const [questions, setQuestions] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([api.stats(), api.history(200)])
      .then(([s, h]) => {
        if (!alive) return;
        setStats(s);
        setRecent(h.items);
        setQuestions(h.count);
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!stats || !recent) return <Loading label="Loading overview" />;

  return (
    <div className="page">
      <div className="stat-grid">
        <div className="card stat">
          <FileText size={18} aria-hidden="true" />
          <div className="stat__value">{stats.documents}</div>
          <div className="stat__label">Documents indexed</div>
        </div>
        <div className="card stat">
          <BookOpen size={18} aria-hidden="true" />
          <div className="stat__value">{stats.chunks}</div>
          <div className="stat__label">Chunks stored</div>
        </div>
        <div className="card stat">
          <MessageSquare size={18} aria-hidden="true" />
          <div className="stat__value">{questions}</div>
          <div className="stat__label">Questions asked (last 200 kept)</div>
        </div>
      </div>

      <div className="quick-actions">
        <button type="button" className="btn btn--primary" onClick={() => onNavigate("chat")}>
          <MessageSquare size={14} aria-hidden="true" /> Ask a question
        </button>
        <button type="button" className="btn" onClick={() => onNavigate("kb")}>
          <Upload size={14} aria-hidden="true" /> Manage documents
        </button>
      </div>

      <section className="card">
        <h2 className="section-title">Recent questions</h2>
        {recent.length === 0 ? (
          <Empty title="No questions yet" hint="Questions you ask appear here with their status." />
        ) : (
          <ul className="list">
            {recent.slice(0, 5).map((item) => (
              <li key={item.ts + item.question} className="list__row">
                <span className="list__main">{item.question}</span>
                <span className={"pill pill--" + item.status}>{item.status.replace("_", " ")}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
