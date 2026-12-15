# DevPilot AI: status and architecture

Snapshot taken 2026-12-12 on branch devpilot-redesign. Agent branches may have moved since then.

## Architecture

```mermaid
flowchart LR
  U[Browser] --> ST[Streamlit UI frontend/app.py, 12 pages]
  U -.-> RX[React app web/ Vercel option, not deployed]
  ST --> API[FastAPI backend backend/main.py]
  RX -.-> API
  API --> AUTH[Auth: dev, admin password, OIDC pending]
  API --> SVC[Services: chat, indexing, codegraph, codeanalysis, kb_user, usage, settings_history]
  SVC --> AGENTS[LangGraph agents]
  AGENTS --> MCP[MCP server mcp_server port 8001]
  MCP --> GH[GitHub API]
  SVC --> GH
  SVC --> LLM[OpenRouter free models; Groq configured, not called]
  SVC --> VEC[Qdrant: embedded or server]
  SVC --> DB[(SQLite, WAL, one file)]
  AGENTS --> VEC
```

Hosting: one Docker image and docker-compose.yml with SQLite and Qdrant. No Postgres and no Render. The Cloudflare quick tunnel is currently down.

## Completed and merged into devpilot-redesign

| Item | Commit |
|---|---|
| WIP checkpoint of in-progress work | f450618 |
| SQLite-only compose, Render removed | ed71435 |
| /healthz route and architecture doc | 3e7e7d7 |
| Design decisions doc | eb8ebb9 |
| Overview dashboard on real data | bb35177 |
| QA fixes D4 and D5, Overview shortcut fallback, QA report | 508e6eb |
| React web app ready for Vercel (configurable API base) | a9f3e75 |
| Explorer code analysis backend | 9c89467 |
| KB per-user, MCP connections, usage dashboard | 6aac223 |
| Settings and conversation history, migration 0005 | 6ffb76b, import fix after it |

## Pending

| Item | State |
|---|---|
| Explorer API routes and both pages | Branch agent/explorer-graph at 034ecf0, not merged. Dry run shows a conflict in backend/main.py (router registration). |
| Explorer live data | Indexer drops files whose blob fetch fails and still reports done. Rate limit caused it in the test. Needs a fix. |
| Explorer pytest | 2 failures reported by the agent (HTTP 429 where 403 expected). It says the same failures occur on the base commit. Not yet checked. |
| Bug Investigation, Code Review, CI/CD pages | Agent has 15 uncommitted files, no commit yet. |
| Verification of merged main: migrations, mypy, full pytest | Not run. |
| KB agent e2e test | Still references the deleted Documents page. Expected to fail. |
| Defect D1: MCP outage answered as "not enough evidence" | Open. |
| Defect D2: local Qdrant can't be shared by backend and MCP | Open. Intended fix is Qdrant server mode. |
| Defect D3: bug mode makes claims not in the code | Open, most serious. |
| Chat page: stop, regenerate, edit-and-resend | Not started. |
| Playwright browser tests | Not started. |
| QA on six public repos | Not started. Two repos run via API only. |
| QA fixes | Not started. |
| Docker image build, Cloudflare fallback | Not verifiable here (no Docker). |
| Google login | Deferred by user. |
| Public backend tunnel | Down. Needs restart. |
| Streamlit on port 8501 | Not started by this work. Runs without dev login, so only the admin form shows. |
| Local dev UI on port 8502 | Dev login, bound to 127.0.0.1. |
