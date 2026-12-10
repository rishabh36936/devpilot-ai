// Shapes returned by the knowledge-base API (backend/api/kb.py). Keep in sync with the backend.

export interface Stats {
  documents: number;
  chunks: number;
}

export interface DocumentRow {
  file: string;
  chunks: number;
  pages: number;
  doc_hash: string;
  on_disk: boolean;
}

export interface IngestResult {
  file: string;
  status: "indexed" | "unchanged" | "duplicate" | "error";
  chunks: number;
  detail: string;
}

export interface Hit {
  file: string;
  page: number;
  chunk_index: number;
  score: number;
  snippet: string;
}

export interface Citation {
  number: number;
  file: string;
  page: number;
  chunk_index: number;
  chunk_id: string;
  snippet: string;
}

export interface ToolCallEvent {
  type: "tool_call";
  id: string;
  name: string;
  arguments: Record<string, unknown>;
}

export interface ToolResultEvent {
  type: "tool_result";
  name: string;
  ok: boolean;
  output: unknown;
  error: string;
  duration_ms: number;
}

export interface RetrievalEvent {
  type: "retrieval";
  grounded: boolean;
  best_score: number;
  hits: Hit[];
}

export interface FinalEvent {
  type: "final";
  status: "answered" | "not_found" | "error";
  text: string;
  citations: Citation[];
  tools_used: string[];
  dropped_citations?: number[];
  best_score?: number;
}

export type AskEvent = RetrievalEvent | ToolCallEvent | ToolResultEvent | FinalEvent;

export interface HistoryItem {
  ts: string;
  question: string;
  status: "answered" | "not_found" | "error";
  answer?: string;
  citations?: number;
  tools_used?: string[];
  latency_ms?: number;
  user?: string;
}

export interface ToolSpec {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
}
