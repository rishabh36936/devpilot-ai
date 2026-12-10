# BLOCKERS

1. RESOLVED (2026-12-10): Postgres credentials were rejected. Decision: SQLite is the default database (free, self-hosted, worked earlier through the Cloudflare tunnel). DATABASE_URL=sqlite+aiosqlite:///./devpilot.db in .env.example and in the local .env (git-ignored). Postgres remains supported by changing DATABASE_URL.
2. Docker compose, Ollama, and the OpenTelemetry collector are not verified in this environment.
3. Stopping an old backend process was denied by the auto-mode classifier. It runs pre-migration code on port 8000; a fresh instance runs on port 8001.
4. Web build (web/dist) is git-ignored. Run `npm ci && npm run build` in web/ before starting the backend to serve /app.
