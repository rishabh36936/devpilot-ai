# BLOCKERS

1. RESOLVED (2026-12-10): Postgres credentials were rejected. Decision: SQLite is the default database (free, self-hosted, worked earlier through the Cloudflare tunnel). DATABASE_URL=sqlite+aiosqlite:///./devpilot.db in .env.example and in the local .env (git-ignored). Postgres remains supported by changing DATABASE_URL.
2. Docker compose, Ollama, and the OpenTelemetry collector are not verified in this environment.
3. Stopping an old backend process was denied by the auto-mode classifier. It runs pre-migration code on port 8000; a fresh instance runs on port 8001.
4. Web build (web/dist) is git-ignored. Run `npm ci && npm run build` in web/ before starting the backend to serve /app.

## GitHub token rejected for live indexing (2026-12-10)

- Symptom: `POST` connect returned 502 `github_error` ("GitHub token is invalid or expired (401)"). Index start returned 403 "no access to this repository (connect it first or ask an admin)".
- Impact: live indexing of a new repo is blocked. A status read still showed an earlier index of `pallets/itsdangerous` (40 files, 213 chunks, commit 672971d6 on main), and the grounded chat answer was produced from that index with citations.
- Attempts: 2 (connect, then index start). Stopped per the rule for repeated failures.
- Next step: an admin replaces `GITHUB_TOKEN` in the local `.env` (never commit it), then re-run connect and index.
- Verified without GitHub: streamed chat over the existing index with visible tool calls (repository_understanding agent, tool_call/tool_result/retrieval events), and citations.
