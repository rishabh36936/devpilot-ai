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

Render is not used (the project owner does not want it; `render.yaml` was removed). Hugging Face Spaces Docker
hosting needs a PRO subscription, so it is not used either. The backend host is chosen by the account owner; the
image runs on any Docker host, and `docker-compose.yml` runs it locally with bundled Qdrant and SQLite.

Backend env (set as secrets on the host): `OPENROUTER_API_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`
(create with `scripts/set_admin_password.sh`), `INTERNAL_SIGNING_KEY` (>=32 chars). Optional: `GITHUB_TOKEN`
(public repos work without it at 60 requests/hour). The full env list is in `.env.example`.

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

## React web app on Vercel (chosen 2026-12-12)
Vercel hosts the static React app in `web/`. The backend stays on a Docker host (see above).
1. Vercel dashboard -> Add New Project -> import this repo. Set **Root Directory** to `web`. Framework preset: Vite
   (`web/vercel.json` sets the build command `npm run build`, output `dist`, and the SPA rewrite).
2. Environment Variables (Production): `VITE_API_BASE=https://<your-backend-host>` (public HTTPS, no trailing slash).
   Do not put any provider key here; the browser must not hold secrets.
3. On the backend host set `CORS_ORIGINS=https://<your-vercel-app>.vercel.app` (comma-separated if several).
   Verified locally: the allowed origin gets `Access-Control-Allow-Origin`; another origin gets no header.
4. Sign in with dev login (`AUTH_MODE=dev`) until Google OIDC is configured.
Deploying from the Vercel side needs your Vercel account; nothing has been deployed yet.

## Free-tier limits
Free hosts sleep when idle (first request ~1 minute). SQLite and Qdrant live on the container disk, so chat history
and indexed repositories reset when the container restarts; re-indexing a small repo takes about a minute. For
persistence, point `DATABASE_URL` at a free Neon/Supabase Postgres and `QDRANT_URL` at a free Qdrant Cloud cluster.
