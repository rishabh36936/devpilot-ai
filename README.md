# DevPilot AI

Engineering assistant that connects to real GitHub repositories, indexes them (hybrid RAG), and answers with
citations. A LangGraph supervisor routes each question to the minimum set of specialist agents, which call
GitHub and the index **only through MCP tools** discovered at run time.

**Chat flow:** paste a public GitHub URL (sidebar box or inside a message) → DevPilot connects and indexes it →
ask questions → streamed, cited answers that state which commit was indexed.

| Demo | Ask (Chat page) |
|---|---|
| Java execution flow | "Explain how a new owner is created end to end, controller to repository" |
| Failed CI run | mode *CI/CD Intelligence*: "Analyse the most recent failed run on main" |
| Review + tests | mode *Code Review*: "Review OwnerController and generate JUnit 5 + Mockito tests" |

## Quick start (local)
```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
docker run -d --name dp-qdrant -p 6333:6333 qdrant/qdrant
export OPENROUTER_API_KEY=...            # backend only
export GITHUB_TOKEN=$(gh auth token)     # optional for public repos, raises rate limits (60 -> 5000/h)
source scripts/dev_env.sh && bash scripts/dev_up.sh          # API :8000, MCP :8001 (sqlite + dev auth)
BACKEND_URL=http://localhost:8000 FRONTEND_AUTH_MODE=dev .venv/bin/streamlit run frontend/app.py
```
Full stack: `docker compose up --build` (Streamlit, FastAPI, FastMCP, Postgres, Qdrant, health checks, volumes).

## Verify
```bash
ruff check . && mypy backend mcp_server frontend && pytest -q -m "not live"
pytest -m live            # needs OPENROUTER_API_KEY + GITHUB_TOKEN + running Qdrant
```
Docs: [architecture](docs/architecture.md) · [setup](docs/setup.md) · [rag-design](docs/rag-design.md) ·
[mcp-design](docs/mcp-design.md) · [security](docs/security.md) · [api](docs/api.md) · [deployment](docs/deployment.md)
