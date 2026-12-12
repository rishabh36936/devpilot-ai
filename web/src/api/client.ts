// Thin client for the DocPilot API. The bearer token lives in localStorage. No provider key reaches the browser.
import { API_BASE } from "./base";
import type { DocumentRow, HistoryItem, IngestResult, Stats, ToolSpec } from "./types";

const BASE = `${API_BASE}/api/v1`;
const TOKEN_KEY = "docpilot.token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export const session = {
  get(): string | null {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token: string): void {
    localStorage.setItem(TOKEN_KEY, token);
  },
  clear(): void {
    localStorage.removeItem(TOKEN_KEY);
  },
};

function authHeaders(): Record<string, string> {
  const token = session.get();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown; message?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (typeof body.message === "string") return body.message;
  } catch {
    // not JSON: fall through
  }
  return res.statusText || `Request failed (${res.status})`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...authHeaders(), ...((init.headers as Record<string, string>) ?? {}) };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(BASE + path, { ...init, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the DocPilot backend. Check the connection and try again.");
  }
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  return (await res.json()) as T;
}

export const api = {
  stats: () => request<Stats>("/kb/stats"),
  documents: () => request<{ documents: DocumentRow[]; count: number }>("/kb/documents"),
  history: (limit = 100) => request<{ items: HistoryItem[]; count: number }>(`/kb/history?limit=${limit}`),
  tools: () => request<{ tools: ToolSpec[]; count: number }>("/kb/tools"),
  reindex: () => request<{ results: IngestResult[]; documents: number; chunks: number }>("/kb/ingest", { method: "POST" }),
  remove: (file: string) =>
    request<{ file: string; chunks_removed: number }>(`/kb/documents/${encodeURIComponent(file)}`, { method: "DELETE" }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<IngestResult>("/kb/documents", { method: "POST", body: form });
  },
};
