import { AlertTriangle, CheckCircle2, Loader2, Wrench } from "lucide-react";
import type { ToolCallEvent, ToolResultEvent } from "../api/types";

export interface ToolRun {
  call: ToolCallEvent;
  result?: ToolResultEvent;
}

// One visible card per tool call: what the model asked for, and what came back, or why it failed.
export function ToolCard({ run }: { run: ToolRun }) {
  const { call, result } = run;
  const state = !result ? "running" : result.ok ? "ok" : "error";
  return (
    <div className={"tool-card tool-card--" + state} aria-label={"Tool call " + call.name}>
      <div className="tool-card__head">
        <Wrench size={14} aria-hidden="true" />
        <span className="tool-card__name">{call.name}</span>
        <span className="tool-card__status">
          {state === "running" && (
            <>
              <Loader2 size={14} className="spin" aria-hidden="true" /> running
            </>
          )}
          {state === "ok" && (
            <>
              <CheckCircle2 size={14} aria-hidden="true" /> {result?.duration_ms} ms
            </>
          )}
          {state === "error" && (
            <>
              <AlertTriangle size={14} aria-hidden="true" /> failed
            </>
          )}
        </span>
      </div>
      <pre className="tool-card__body">{JSON.stringify(call.arguments, null, 2)}</pre>
      {result && (
        <div className="tool-card__result">
          {result.ok ? (
            <pre>{JSON.stringify(result.output, null, 2)}</pre>
          ) : (
            <div className="tool-card__error">{result.error}</div>
          )}
        </div>
      )}
    </div>
  );
}
