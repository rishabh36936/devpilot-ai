# Plan 001: Implementation plan (draft)

Written for: team members who need to know where each piece lives.

## Architecture (as built)
- **Frontend** (`frontend/`): Streamlit. Calls only the backend API. Holds no backend secrets. Hosted on Streamlit Community Cloud.
- **Backend** (`backend/`): FastAPI with RBAC, repository access checks, and streaming responses. Hosted as a Docker container (SnapDeploy).
- **Agents** (`backend/agents/`): a LangGraph supervisor routes each question to specialist agents. Tools are reached only through the MCP client.
- **MCP server** (`mcp_server/`): FastMCP tools. Read-only by default. Each call checks permissions from a signed context header.
- **RAG** (`backend/rag/`): parsing, chunking, embeddings, Qdrant storage, hybrid retrieval, reranking, citation checks.
- **Storage**: PostgreSQL for ownership, indexing status, conversations and approvals. Qdrant for vectors and chunk payloads.

## Ingestion pipeline
1. Resolve the branch head commit.
2. Compare with the last completed index run.
3. Diff changed files; delete stale chunks for changed or removed files.
4. Embed only changed files, then record the new commit SHA.

## Retrieval pipeline
Classify and rewrite the query, run dense + keyword + exact-symbol search, fuse with RRF, rerank with a cross-encoder, deduplicate, compress, and attach citations.

## Where the code lives
| Concern | Location |
|---|---|
| Chunking and parsing | `backend/rag/parsing.py` |
| Vector store | `backend/rag/store.py` |
| Retrieval | `backend/rag/retrieval.py` |
| Grounded answers | `backend/rag/answer.py` |
| Agents | `backend/agents/graph.py` |
| Tools | `mcp_server/tools/` |
| Design details | `docs/rag-design.md`, `docs/architecture.md` |

## Known gaps
- Deployment docs still describe Hugging Face for the backend. The live target is SnapDeploy; update `docs/architecture.md` and `docs/deployment.md`.
- `mypy` reports 8 errors in 3 files and `ruff` reports 1 fixable issue, so the README's verify step doesn't pass cleanly yet.
