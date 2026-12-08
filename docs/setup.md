# Setup

1. **Python 3.12**, Docker (for Qdrant/Postgres). `pip install -e ".[dev]"`.
2. **OpenRouter key** → `OPENROUTER_API_KEY` (backend env only). Defaults use `:free` models with a fallback chain
   (`LLM_MODEL`, `LLM_FALLBACK_MODELS`). Free models are rate-limited and sometimes slow; 429/timeouts retry then fall back.
3. **GitHub token** (optional for public repos): fine-grained PAT, read-only (Contents, Metadata, Pull requests,
   Issues, Actions). Without it public repos work at 60 requests/h; **failed-run logs need a token** (GitHub requires auth for log download).
4. **Auth**: `AUTH_MODE=dev` (only with `DEVPILOT_ENV=development|test`; refuses to start otherwise) or `AUTH_MODE=oidc`
   with `OIDC_ISSUER`/`OIDC_CLIENT_ID`; configure `[auth]` in `.streamlit/secrets.toml` (see the `.example`).
5. **Roles**: first sign-in gets `DEFAULT_ROLE`; emails in `ADMIN_EMAILS` are ADMIN. Admins change roles in Settings.
6. **Public repos**: any DEVELOPER can connect one (URL or `owner/name`); private repos need an admin grant.

Upgrade notes: versions are pinned in `pyproject.toml` (verified 2026-12-07); bump LangGraph/FastMCP/langchain-mcp-adapters together.

## Sign in with Google

1. Google Cloud Console → *APIs & Services* → *OAuth consent screen* (External is fine; add yourself as a test user while in "Testing").
2. *Credentials* → *Create credentials* → *OAuth client ID* → type **Web application**. Add the authorised redirect URI
   `http://localhost:8501/oauth2callback` (and your deployed `https://<app>.streamlit.app/oauth2callback` later).
3. `bash scripts/setup_google_auth.sh` — paste the client ID and secret (secret input is hidden; the file is gitignored, mode 600).
4. `export ADMIN_EMAILS=you@gmail.com` (your Google address → ADMIN on first sign-in; everyone else is `DEFAULT_ROLE`, VIEWER).
   Optionally restrict access: `export OIDC_ALLOWED_DOMAINS=yourco.com` and/or `OIDC_ALLOWED_EMAILS=a@x.com`.
5. `source scripts/dev_google_env.sh && bash scripts/dev_up.sh`, then start Streamlit from the same shell:
   `.venv/bin/streamlit run frontend/app.py --server.port 8501`.

The browser signs in with Google; Streamlit forwards the Google ID token to the backend, which verifies its signature
(Google JWKS), audience (`OIDC_CLIENT_ID`), expiry and `email_verified` on every request. Roles live in the database.
