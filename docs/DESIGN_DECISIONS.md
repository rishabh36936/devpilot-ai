# Design decisions (2026-12-12, lead)

Each decision lists the evidence in the repo it rests on. Where the brief and the repo disagree, the decision says which one wins.

## 1. Frontend and hosting (revised 2026-12-12 by the user's choice of option 2)
- The user chose: the React app in web/ is deployed on Vercel. The backend runs on a Docker host with persistent disk.
- Why not Streamlit on Vercel: Vercel has no official Streamlit support (see docs/deployment.md). Streamlit stays in the repo for local use and is not deployed. The earlier plan put Streamlit on Streamlit Community Cloud; the user has not said whether that stays.
- web/ therefore is NOT retired. Its API base is set at build time with VITE_API_BASE (web/src/api/base.ts). The backend allows the Vercel origin through CORS_ORIGINS, verified with a preflight check.
- Known gap: the React app covers the chat, knowledge base, overview, tools, history and settings views only. The Streamlit app has the 12 pages from the brief. Pages missing from the React app need building before the brief is met.

## 2. Navigation: exactly the 12 pages from the brief
- Today frontend/app.py lists 13 pages, including a separate Documents page.
- Decision: Documents becomes a tab inside RAG Knowledge Base. The sidebar then has the 12 pages in the brief order, with the existing Material Symbols icons (no emoji).

## 3. Active repo and isolation
- Decision: one session object active_repo (owner/name, repo id, branch). Each page keeps its state under a key made of user id plus repo id, so switching repos or pages cannot show stale data.
- Every API call already carries the signed-in user (RBAC in backend/api/deps.py), so cross-user isolation is enforced on the server, not only in the UI.

## 4. Background jobs
- Decision: the existing IndexRun table (backend/models/tables.py) is the job record. Its status drives progress polling. On startup, runs left in an active state are marked for resume. The index_runs_orphaned warning already exists in the logs.
- Hash-based incremental re-index uses the existing IndexedFile table.

## 5. Database: SQLite only
- Already set in backend/database/session.py: WAL mode and a 30 s busy timeout. Single-writer discipline comes from running one API process per container.
- Postgres was removed from docker-compose.yml in commit ed71435.

## 6. Auth
- Dev login is the test auth mode now. Google OIDC is deferred until credentials exist. Roles (ADMIN, DEVELOPER, VIEWER) stay enforced in backend dependencies.

## 7. LLM routing
- Answers: LLM_MODEL (a verified free model, listed by the live OpenRouter models API on 2026-12-12).
- Routing and summaries: LLM_FAST_MODEL is currently openrouter/free, a meta-router, not a named model. It is unverified and must be tested in QA before it is trusted. If it fails, use a free model from the live list.

## 8. Health and deployment
- /healthz is the health route (added in commit 3e7e7d7). /health stays as an alias.
- One Docker image (Dockerfile) and docker-compose.yml with SQLite. The Cloudflare Tunnel fallback is documented but not verified (Docker is not available in this environment).
- No Render, Vercel or Hugging Face Spaces.

## 9. Design system
- Keep frontend/styles/theme.py as the single source of tokens and components (page_header, section, empty_state, kpi_row). New pages use these helpers instead of inline styles.

## 10. Verification gate
- ruff check . , mypy backend mcp_server frontend, and pytest -m "not live". Browser checks (Playwright) come after the pages exist.
