import { AlertTriangle, Inbox, Loader2 } from "lucide-react";

export function Loading({ label }: { label: string }) {
  return (
    <div className="state state--loading" role="status">
      <Loader2 size={18} className="spin" aria-hidden="true" /> {label}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="alert alert--error" role="alert">
      <AlertTriangle size={16} aria-hidden="true" /> <span>{message}</span>
      {onRetry && (
        <button type="button" className="btn btn--ghost btn--sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ title, hint }: { title: string; hint: string }) {
  return (
    <div className="state state--empty">
      <Inbox size={20} aria-hidden="true" />
      <div className="state__title">{title}</div>
      <div className="muted">{hint}</div>
    </div>
  );
}
