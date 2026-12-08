# Deployment (free tier)

| Part | Host | Notes |
|---|---|---|
| Frontend | Streamlit Community Cloud | `frontend/app.py`, deps from `frontend/requirements.txt`. Secrets: `BACKEND_URL`, `[auth]` OIDC block. No backend secrets. |
| Backend + MCP | Hugging Face Space (Docker) | `Dockerfile`; port 7860; MCP on loopback sidecar. Secrets set in Space settings. |
| PostgreSQL | Neon free | `DATABASE_URL=postgresql+asyncpg://…`; run `alembic upgrade head`. LangGraph checkpoints use the same DB. |
| Qdrant | Qdrant Cloud free (1 GB) | `QDRANT_URL`, `QDRANT_API_KEY`. |
| LLM | OpenRouter `:free` models | `OPENROUTER_API_KEY` on the backend only. |

Steps: create Neon DB + Qdrant cluster → create the Space with env vars from `.env.example` (`DEVPILOT_ENV=production`,
`AUTH_MODE=oidc`, `INTERNAL_SIGNING_KEY`, CORS for the Streamlit URL) → deploy frontend with `BACKEND_URL=https://<space>.hf.space`.
Optional tracing: set `OTEL_EXPORTER_OTLP_ENDPOINT`. Free hosts sleep when idle; the first request is slow.
**Not verified in this repo:** actual Streamlit Cloud / HF Space / Neon / OIDC deployment (needs your accounts); only the
config shape and the local separate-URL topology were exercised.
