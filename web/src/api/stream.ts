// Streams one question through POST /kb/ask. The backend sends Server-Sent Events: "event: <type>" then "data: <json>".
import type { AskEvent } from "./types";
import { ApiError, session } from "./client";
import { API_BASE } from "./base";

export async function askStream(
  question: string,
  onEvent: (event: AskEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = session.get();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/v1/kb/ask`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) return;
    throw new ApiError(0, "Cannot reach the DocPilot backend. Check the connection and try again.");
  }
  if (!res.ok || !res.body) {
    let message = res.statusText || `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // keep the default message
    }
    throw new ApiError(res.status, message);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut = buffer.indexOf("\n\n");
    while (cut !== -1) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const event = parseBlock(block);
      if (event) onEvent(event);
      cut = buffer.indexOf("\n\n");
    }
  }
}

function parseBlock(block: string): AskEvent | null {
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("data: ")) data += line.slice(6);
  }
  if (!data) return null;
  try {
    return JSON.parse(data) as AskEvent;
  } catch {
    return null;
  }
}
