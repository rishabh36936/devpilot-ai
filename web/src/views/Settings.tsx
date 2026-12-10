import { useEffect, useState } from "react";
import { LogOut } from "lucide-react";
import { session } from "../api/client";

interface SettingsProps {
  onSignOut: () => void;
}

type Health = { state: "checking" } | { state: "ok"; detail: string } | { state: "down"; detail: string };

// Real backend health, checked from this browser. No keys or internal settings are shown.
export function Settings({ onSignOut }: SettingsProps) {
  const [health, setHealth] = useState<Health>({ state: "checking" });

  useEffect(() => {
    let alive = true;
    fetch("/health")
      .then(async (res) => {
        if (!alive) return;
        if (res.ok) setHealth({ state: "ok", detail: "Backend responded (HTTP " + res.status + ")." });
        else setHealth({ state: "down", detail: "Backend returned HTTP " + res.status + "." });
      })
      .catch(() => alive && setHealth({ state: "down", detail: "No response from the backend." }));
    return () => {
      alive = false;
    };
  }, []);

  const signedIn = session.get() !== null;

  return (
    <div className="page">
      <section className="card">
        <h2 className="section-title">Session</h2>
        <p className="muted">{signedIn ? "This browser holds a sign-in token. It is stored only in this browser." : "Not signed in."}</p>
        <button type="button" className="btn btn--danger" onClick={onSignOut}>
          <LogOut size={14} aria-hidden="true" /> Sign out
        </button>
      </section>
      <section className="card">
        <h2 className="section-title">Backend</h2>
        {health.state === "checking" && <p className="muted">Checking...</p>}
        {health.state !== "checking" && (
          <p>
            <span className={"pill pill--" + (health.state === "ok" ? "answered" : "error")}>{health.state === "ok" ? "online" : "offline"}</span>{" "}
            {health.detail}
          </p>
        )}
      </section>
    </div>
  );
}
