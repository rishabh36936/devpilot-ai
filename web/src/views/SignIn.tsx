import { useState, type FormEvent } from "react";
import { session } from "../api/client";
import { API_BASE } from "../api/base";

interface SignInProps {
  onSignedIn: () => void;
}

// Development sign-in. The backend issues a bearer token; the browser stores only that token.
export function SignIn({ onSignedIn }: SignInProps) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("VIEWER");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/dev-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), role }),
      });
      if (!res.ok) {
        setError(res.status === 404 ? "Development sign-in is not enabled on this backend." : "Sign-in failed. Check the email and try again.");
        return;
      }
      const body = (await res.json()) as { access_token: string };
      session.set(body.access_token);
      onSignedIn();
    } catch {
      setError("Cannot reach the DocPilot backend. Check the connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="signin">
      <form className="card signin__card" onSubmit={submit}>
        <div className="brand-mark brand-mark--lg" aria-hidden="true">D</div>
        <h1 className="signin__title">Sign in to DocPilot</h1>
        <p className="muted">Answers come only from your documents, with citations.</p>
        <label className="field">
          <span>Email</span>
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        <label className="field">
          <span>Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="VIEWER">Viewer (ask questions)</option>
            <option value="DEVELOPER">Developer (also upload and manage documents)</option>
          </select>
        </label>
        {error && <div className="alert alert--error" role="alert">{error}</div>}
        <button className="btn btn--primary btn--block" type="submit" disabled={busy || !email.trim()}>
          {busy ? "Signing in..." : "Sign in"}
        </button>
      </form>
    </div>
  );
}
