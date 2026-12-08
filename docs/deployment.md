# Deployment (free tier)

| Part | Host | Notes |
|---|---|---|
| Frontend | Streamlit Community Cloud | `frontend/app.py`, deps from `frontend/requirements.txt`. Secrets: `BACKEND_URL`, `[auth]` OIDC block. No backend secrets. |
| Backend + MCP | Render web service (Docker) via `render.yaml` (service `devpilot-api`) | `Dockerfile`; MCP on loopback sidecar. Secrets set in the Render dashboard. |
| PostgreSQL | Render free Postgres (or Neon) | `DATABASE_URL=postgresql+asyncpg://…`; run `alembic upgrade head`. LangGraph checkpoints use the same DB. |
| Qdrant | Qdrant Cloud free (1 GB) | `QDRANT_URL`, `QDRANT_API_KEY`. |
| LLM | OpenRouter `:free` models | `OPENROUTER_API_KEY` on the backend only. |

## Streamlit Community Cloud (frontend)

1. Deploy the backend first (Render Blueprint: deploy `render.yaml`, but you may delete the `devpilot-frontend` service). Set `OPENROUTER_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`, `GITHUB_TOKEN`.
2. At https://share.streamlit.io choose **Create app** → this repo, branch `main`, **main file path `frontend/app.py`**. Python 3.12. Dependencies come from `frontend/requirements.txt` (next to the entrypoint).
3. **Advanced settings → Secrets**: paste `.streamlit/secrets.toml.example` and fill in `BACKEND_URL` (your Render API URL), `[auth] redirect_uri` (`https://<app>.streamlit.app/oauth2callback`), `cookie_secret` (long random string) and the Google OAuth client id/secret.
4. In Google Cloud Console add that `redirect_uri` to the OAuth client's authorized redirect URIs. The backend's `OIDC_CLIENT_ID` must match the client id used here, and `ADMIN_EMAILS` should include your login.
5. Reboot the app after changing secrets. If the API is asleep (free tier) the first request takes about 1 minute.

Other backend steps: set `DEVPILOT_ENV=production`, `AUTH_MODE=oidc`, `INTERNAL_SIGNING_KEY` (the Blueprint covers these).
Optional tracing: set `OTEL_EXPORTER_OTLP_ENDPOINT`. Free hosts sleep when idle; the first request is slow.
**Not verified in this repo:** actual Streamlit Cloud / HF Space / Neon / OIDC deployment (needs your accounts); only the
config shape and the local separate-URL topology were exercised.
