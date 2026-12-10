# Deployment (free tier)

| Part | Host | Cost | Notes |
|---|---|---|---|
| Frontend (Streamlit) | Streamlit Community Cloud | free, no card | `frontend/app.py`, deps from `frontend/requirements.txt` |
| Backend (FastAPI + MCP + Qdrant + SQLite) | any Docker host, see below | free plan | one image: `Dockerfile` |
| Database | SQLite inside the backend container | free | `DATABASE_URL=sqlite+aiosqlite:////data/devpilot.db` (ephemeral on free hosts) |
| Vector DB | Qdrant server bundled in the image | free | starts automatically when `QDRANT_URL` is empty |
| LLM | OpenRouter `:free` models | free | `OPENROUTER_API_KEY` on the backend only |

## Backend hosting: what was verified
The image was built and run locally in production mode (`DEVPILOT_ENV=production`, SQLite, bundled Qdrant, admin login):
health checks pass, a public repo was indexed (40 files, 213 chunks) and a cited answer was produced. Idle RAM is ~350 MB.

Hosts tried while preparing this deployment:
- **Render** (`render.yaml`, free plan): the API returns HTTP 402 until a payment card is on file. The plan itself is $0.
- **Hugging Face Spaces**: Docker Spaces now require a PRO subscription (static Spaces only are free).
So the backend still needs a host the account owner chooses (Render with a card on file is the quickest: deploy `render.yaml`).

Backend env (set as secrets on the host): `OPENROUTER_API_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`
(create with `scripts/set_admin_password.sh`), `INTERNAL_SIGNING_KEY` (>=32 chars). Optional: `GITHUB_TOKEN`
(public repos work without it at 60 requests/hour). Everything else is in `render.yaml`.

## Streamlit Community Cloud (frontend)
1. https://share.streamlit.io -> Create app -> repo `rishabh36936/devpilot-ai`, branch `main`, main file `frontend/app.py`, Python 3.12.
2. Advanced settings -> Secrets:
   ```toml
   BACKEND_URL = "https://<your-backend-url>"
   FRONTEND_AUTH_MODE = "oidc"
   ```
   Without an `[auth]` block the login page shows only the administrator username/password form. To add Google
   sign-in, paste the `[auth]` block from `.streamlit/secrets.toml.example`.
3. Sign in with the admin username and the password whose hash you set on the backend.

## Free-tier limits
Free hosts sleep when idle (first request ~1 minute). SQLite and Qdrant live on the container disk, so chat history
and indexed repositories reset when the container restarts; re-indexing a small repo takes about a minute. For
persistence, point `DATABASE_URL` at a free Neon/Supabase Postgres and `QDRANT_URL` at a free Qdrant Cloud cluster.
