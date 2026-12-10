import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ToolSpec } from "../api/types";
import { Empty, ErrorBox, Loading } from "../components/States";

// The list comes from the backend registry, so this page cannot drift from what the model can call.
export function Tools() {
  const [tools, setTools] = useState<ToolSpec[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .tools()
      .then((r) => setTools(r.tools))
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!tools) return <Loading label="Loading tools" />;
  if (tools.length === 0) return <Empty title="No tools registered" hint="The backend registry is empty." />;

  return (
    <div className="page">
      <p className="muted">These are the tools the model can call. Each call appears as a card in Chat.</p>
      <div className="tool-grid">
        {tools.map((t) => (
          <section key={t.name} className="card tool-spec">
            <h2 className="mono tool-spec__name">{t.name}</h2>
            <p>{t.description}</p>
            <details>
              <summary className="muted">Parameters</summary>
              <pre className="tool-card__body">{JSON.stringify(t.parameters, null, 2)}</pre>
            </details>
          </section>
        ))}
      </div>
    </div>
  );
}
