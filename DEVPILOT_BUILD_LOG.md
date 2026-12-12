# DevPilot AI build log

Branch: devpilot-redesign. Lead log. Each entry records a command that was run and its real result.

## 2026-12-12: Phase 0 audit (lead)

### Working tree
- git status: 58 modified and 20 untracked files, all user work in progress. Nothing was committed in this session, so that work is untouched apart from the type-only fixes listed below.
- Parallel agents in git worktrees start from HEAD and would not see this WIP. Commit or stash it before any Phase 1 agent is spawned.
- Python 3.12.16 in .venv. Dependencies pinned in pyproject.toml.

### Baseline checks
| Check | Command | Result |
|---|---|---|
| Non-live tests, before edits | .venv/bin/pytest -q -m "not live" | 374 passed, 6 deselected |
| Lint | .venv/bin/ruff check . | All checks passed (exit 0) |
| Types, before edits | .venv/bin/mypy backend mcp_server frontend | 9 errors in 6 files |
| Types, after edits | same | Success: no issues found in 142 source files |
| Non-live tests, after edits | same as first row | 374 passed, 6 deselected (exit 0) |
| Format | .venv/bin/ruff format --check backend frontend mcp_server tests | 13 files would be reformatted. Not in the documented gate, so not changed. |

### Type-only fixes (no behavior change)
- backend/tools/calculator.py: _BIN and _UNARY annotated as dict[type, Any].
- frontend/components/code_graph.py: deg is defaultdict(float); _clustered_layout takes Mapping[int, float]. The Counter import stays because other code in the file uses it.
- frontend/pages/repo_explorer.py: the selectbox result gets "or empty string", so the folder path is never None.
- frontend/pages/chat.py: starter-button columns renamed to starter_cols (it clashed with an earlier cols).
- backend/api/kb.py: error-path dict renamed to error_final with type dict[str, Any] (it clashed with the later final).
- frontend/app.py: urlparse(str(st.context.url)).

### Live checks (run this session, no key values printed)
- OpenRouter GET /api/v1/models returned HTTP 200 with 466 models, 14 of them free. The configured LLM_MODEL (nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free) is in that free list.
- GitHub GET /user with the GITHUB_TOKEN returned HTTP 200 and the expected login. The 2026-12-10 "token expired" blocker in BLOCKERS.md is stale; re-verify through the app before relying on it.
- Google OIDC discovery document returned HTTP 200. But OIDC_CLIENT_ID in .env is still the placeholder your-google-oauth-client-id.apps.googleusercontent.com. Google login is NOT configured.
- The API (backend.main:create_app) started on a spare port. GET /health returned "degraded" with vector_db error, because QDRANT_URL points at localhost:6333 and nothing listens there (Docker is not available in this environment).
- With QDRANT_URL set to empty (the embedded local Qdrant mode the .env comment describes), GET /health returned status ok for database, openrouter_key, github_token and vector_db. That is the verified local run path for this environment.
- .env line 68 (SMTP_FROM) has an unquoted value with spaces. Shell sourcing fails on it. pydantic-settings reads it fine, but any script that sources .env will break.

### Gaps against the brief (verified by reading the code)
- Health route is /health, not /healthz.
- docker-compose.yml, render.yaml and the Dockerfile reference Postgres, which conflicts with the SQLite-only requirement. Not changed yet.
- Google OIDC client ID and secret are not provisioned (see above). Needs the user.
- Streamlit is the platform UI (PROGRESS.md, decided 2026-12-10). The React app in web/ covers only the document knowledge base. Decide whether web/ is kept.
- No Ollama and no OpenTelemetry collector in the stack (docs/AUDIT.md).
- No Playwright E2E run, no QA runs on the six public test repos, no QA_REPORT.md.
- Phases 1 and 2 (agents A1 to A11, merge, end-to-end wiring) not started.
- SnapDeploy: not verified in this environment. Needs a check against its official docs before use.

### Decisions needed from the user
1. Commit or stash the 78 WIP files so Phase 1 agents can branch from a clean base.
2. Google OAuth client ID, client secret and redirect URI for the deployed frontend and backend (AUTH_MODE=oidc).
3. Whether to keep the React web/ app or retire it in favour of Streamlit.
4. Whether SQLite-only should replace the Postgres services in docker-compose.yml and render.yaml.
