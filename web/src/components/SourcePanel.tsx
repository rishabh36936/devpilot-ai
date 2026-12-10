import { FileText, X } from "lucide-react";
import type { Citation, Hit } from "../api/types";

interface SourcePanelProps {
  citation: Citation | null;
  hits: Hit[];
  onClose: () => void;
}

// Shows the cited passage with where it came from. Page 0 means the format has no pages, so chunk number is shown.
export function SourcePanel({ citation, hits, onClose }: SourcePanelProps) {
  const location = citation
    ? citation.file + (citation.page ? ", page " + citation.page : "") + ", chunk " + citation.chunk_index
    : "";
  return (
    <aside className="source-panel" aria-label="Source preview">
      <div className="source-panel__head">
        <FileText size={16} aria-hidden="true" />
        <span className="source-panel__title">{citation ? "Source S" + citation.number : "Sources"}</span>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close source preview">
          <X size={16} aria-hidden="true" />
        </button>
      </div>
      {citation ? (
        <div className="source-panel__body">
          <div className="source-panel__location">{location}</div>
          <blockquote className="source-panel__quote">{citation.snippet}</blockquote>
          <div className="source-panel__note">Passage shown is the first 240 characters of the retrieved chunk.</div>
        </div>
      ) : (
        <div className="source-panel__body">
          {hits.length === 0 && <div className="muted">No passages were retrieved for this question.</div>}
          {hits.map((h, i) => (
            <div key={i} className="source-panel__hit">
              <div className="source-panel__location">
                {h.file + (h.page ? ", page " + h.page : "") + ", chunk " + h.chunk_index}
              </div>
              <div className="source-panel__score">similarity {h.score.toFixed(2)}</div>
            </div>
          ))}
        </div>
      )}
    </aside>
  );
}
