# Repository audit (devpilot-redesign)

Date: 2026-12-10. Method: file inventory, grep for each capstone requirement, and the non-live test run.
Baseline: `pytest -m "not live"` = 310 passed, 6 deselected. Live tests need credentials and network.

## What exists

| Area | Where | Status |
|---|---|---|
| FastAPI app, routes under /api/v1 | backend/main.py, backend/api/* | Works (tests) |
| Auth: dev sign-in, admin, OTP, OIDC settings | backend/api/auth.py, backend/core/roles.py | Dev and admin paths tested in tests/security |
| RBAC: VIEWER < DEVELOPER < ADMIN | backend/core/roles.py, backend/api/deps.py | Tested (tests/security) |
| LangGraph supervisor, dispatch, synthesize | backend/agents/graph.py, supervisor.py, runtime.py | Unit tests with fakes (tests/agents) |
| MCP server (FastMCP): GitHub and engineering tools | mcp_server/server.py, tools/*.py | Tests in mcp_server/tests |
| Hybrid retrieval (dense + BM25) with reranker, Qdrant | backend/rag/retrieval.py, embeddings.py, store.py | Eval harness present; live tests need Qdrant |
| Code parsing: symbols and semantic chunks | backend/rag/parsing.py | Unit tests |
| GitHub client with cache and rate-limit fallback | backend/integrations/github/ | Unit tests |
| Chat streaming, conversations, memory | backend/api/chat.py, backend/services/chat.py | Present |
| OpenTelemetry tracing setup | backend/observability/tracing.py | Present; no collector service in compose |
| Postgres migrations | infrastructure/alembic/versions (3 revisions) | Present |
| Streamlit pages | frontend/pages (12 files) | Present |
| Document knowledge base (this branch) | backend/ingest, backend/docstore/qdrant_store.py, backend/retrieve, backend/answer, backend/agent, backend/api/kb.py | Tested (non-live suite) |
| React document UI (this branch) | web/ | Built; sign-in and chat verified in Chrome |

## Gaps against the capstone brief

- **Frontend choice.** The brief names Streamlit as the platform UI. The React app in web/ serves only the document knowledge base. Decision needed before more UI work.
- **Ollama.** Not in docker-compose.yml and not referenced by code. The brief lists it.
- **OpenTelemetry collector.** Tracing code exists, but no collector service runs.
- **Compose services.** postgres, qdrant, backend, mcp, frontend are defined. No health-checked stack has been run in this environment.
- **Postgres credentials.** The .env DATABASE_URL is rejected. The running app uses a local SQLite fallback.
- **Pages missing from Streamlit.** Testing Assistant, Agent Execution graph, Analytics (usage exists in part), and a Repository Explorer with a code-graph tab (code_graph.py exists).
- **Document ingestion in the Streamlit app.** Uploads for PDF, DOCX, MD, TXT exist only through the new API and React UI.

## Risks

- Two UIs (Streamlit and React) would split effort. One must be chosen.
- No live GitHub or LLM run has been verified in this environment.
- Tests that need Qdrant or a model download depend on local caches.
