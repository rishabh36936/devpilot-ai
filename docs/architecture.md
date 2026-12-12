# DevPilot AI — Architecture & Implementation Plan

_Verified against live docs/APIs on 2026-12-07. Items marked **(verified)** were checked against a live endpoint or package index that day._

## 1. Deployment topology (free tier)

```
 Browser ──► Streamlit Community Cloud  (frontend only; native OIDC; holds NO backend secrets)
                │  HTTPS, Authorization: Bearer <OIDC ID token>   (SSE for streaming)
                ▼
        Any free Docker host (one image: backend + MCP + bundled Qdrant)
        ┌──────────────────────────────────────────────────────────┐
        │ FastAPI :7860  (RBAC, repo ACL, audit, rate limit, SSE)   │
        │   └─ LangGraph agents ──► MCP client ─(loopback HTTP)─┐   │
        │ FastMCP server :8001  (127.0.0.1 only, signed context)◄┘   │
        │ fastembed ONNX: bge-small embedder + MiniLM cross-encoder  │
        └──────┬───────────────┬──────────────────┬─────────────────┘
               ▼               ▼                  ▼
        SQLite file      Qdrant (bundled)     OpenRouter (:free models)  GitHub API (PAT)
```

Decisions (2026-12-12, supersede the diagram above where they differ):
- No Render, no Vercel, no Hugging Face Spaces (PRO required). The backend image runs on any free Docker host.
- SQLite is the only database (`DATABASE_URL=sqlite+aiosqlite:////data/devpilot.db`). Postgres is removed from compose.
- Vector DB: Qdrant (bundled in the image, or local embedded mode when `QDRANT_URL` is empty).
- MCP server runs as a separate process on its own port and speaks real MCP over HTTP.
- Google OIDC is deferred. Dev login is the testing auth mode until Google credentials are added.

Local dev: `docker-compose.yml` runs frontend, backend, mcp and qdrant with health checks and volumes.
Without Docker: SQLite plus Qdrant embedded mode, selected by env only (`QDRANT_URL=`).

## 2. Components & boundaries

| Layer | Package | Rule |
|---|---|---|
| UI | `frontend/` | Pages call only `frontend/services/api_client.py`. No business logic, no backend imports, no secrets. |
| API | `backend/api` | AuthN (OIDC JWT validation) → RBAC dependency → repo-ACL → service call. Rate limit, request IDs. |
| Services | `backend/services` | Business logic (repos, indexing, chat, CI analysis, history). |
| LLM | `backend/integrations/llm` | `LLMProvider` interface; `OpenRouterProvider` (retry, model fallback chain, circuit breaker, streaming, JSON-schema structured output). Agents depend only on the interface. |
| GitHub | `backend/integrations/github` | Async REST client (PAT), ETag-free simple retry/backoff, path-safety, size limits, safe clone via `git` with argv list, no shell, `GIT_TERMINAL_PROMPT=0`, token via header not URL. |
| RAG | `backend/rag` | parsing → chunking → embeddings → Qdrant (dense + BM25 sparse) → hybrid retrieve → cross-encoder rerank → compress → cite. Strategy configurable via `RetrievalConfig`. |
| Agents | `backend/agents` | LangGraph `StateGraph`, typed state; supervisor → only needed specialists → synthesizer w/ citation validation. Tools **only** via MCP client. |
| MCP | `mcp_server/` | FastMCP, 18 typed tools, per-call permission check from a signed context header, read-only by default. |
| Memory | `backend/memory` | Short-term (conversation + investigation state) and long-term (preferences, summaries, resolved issues) in Postgres, scoped by user (+repo). |
| Obs. | `backend/observability` | structlog JSON, trace/request IDs, secret redaction processor, metrics in DB (`tool_calls`, `agent_runs`, `llm_usage`). |

## 3. Security model

* **AuthN**: Streamlit `st.login` (OIDC, Google first) with `expose_tokens=["id"]`; frontend sends the ID token as a Bearer; the **backend** verifies signature (JWKS), `iss`, `aud`, `exp` on every call. Users are upserted by `(issuer, sub)`.
* **Dev auth**: only when `DEVPILOT_ENV=development` **and** `AUTH_MODE=dev`. Backend refuses to start with `AUTH_MODE=dev` in any other env; `/auth/dev-login` is not even mounted otherwise; dev tokens use a distinct `iss` and are rejected by the OIDC path. The frontend shows a permanent red banner in dev mode.
* **RBAC**: `ADMIN` ⊃ `DEVELOPER` ⊃ `VIEWER`, enforced as FastAPI dependencies and re-checked inside MCP tools. Roles live in DB; `ADMIN_EMAILS` bootstraps admins; default role for new users = `VIEWER`.
* **Repo ACL**: a user can use a repo only if an ADMIN/connector granted access (`repo_access`), plus optional `ALLOWED_REPO_OWNERS` allowlist. Checked in API **and** in MCP tools (signed context carries allowed repos).
* **Credentials**: GitHub PAT / OpenRouter key exist only in backend env. MCP context tokens are HMAC-signed, short-lived, contain no secrets. Log redaction processor + secret scanner on every string entering the LLM context or Qdrant.
* **Untrusted content**: repo files, issues, CI logs are wrapped in delimited “untrusted data” blocks, scanned for injection patterns, secrets redacted; agents have no shell/write tools; write tools disabled unless `ENABLE_WRITE_TOOLS=true` **and** an approved `approval_id` bound to the exact params hash.
* **SSRF**: URL ingestion allows https GitHub hosts only by default; resolves DNS and rejects private/loopback/link-local ranges.

## 4. Data model (PostgreSQL)

`users`, `repositories`, `repo_access`, `index_runs`, `indexed_files` (path, sha, blob_sha, lang, chunk_count), `chunks` (id, repo, path, symbol, chunk_type, commit_sha, text hash — text itself is in Qdrant payload), `conversations`, `messages`, `agent_runs` (state snapshot, timings), `tool_calls`, `memories` (kind, scope, content, source_trust), `incidents` (resolved issues), `approvals`, `audit_log`, `llm_usage`.

## 5. RAG design summary (details in docs/rag-design.md)

Query → classify (code / error / doc / ci / general; heuristic + LLM-optional) → rewrite (LLM, with deterministic fallback) → dense (bge-small, 384d) + sparse BM25 (`Qdrant/bm25` via fastembed, identifier-split text) → RRF fusion → metadata filter (repo, branch, path glob, lang) → dedup (content hash + overlap) → cross-encoder rerank (`Xenova/ms-marco-MiniLM-L-6-v2`, ~90 MB) → contextual compression (extract relevant lines around symbol, token budget) → cited context. Modes: `vector`, `bm25`, `hybrid`, `hybrid_rerank` (default) for comparison in eval.

Embeddings: default **fastembed `BAAI/bge-small-en-v1.5`** (local ONNX, 384d, CPU, ~130 MB, no per-token cost).
OpenRouter embeddings are supported behind the same interface, but all `:free` embedding models returned 410/guardrail errors with the project key on 2026-12-07 (verified), so they cannot be the default.

## 6. LLM defaults (verified 2026-12-07)

Free models with `tools` support that answered with this key: `nvidia/nemotron-3-ultra-550b-a55b:free` (primary), `nvidia/nemotron-3.5-lightning:free` (fallback). `google/gemma-4-31b-it:free` (tools + structured outputs) returned upstream 429s; kept as 2nd fallback. Some `:free` models are blocked by account guardrails; the provider treats 404/410/“no endpoints” as *model unavailable* and advances the fallback chain. All configurable via `LLM_MODEL`, `LLM_FALLBACK_MODELS`, `LLM_TEMPERATURE`, `LLM_MAX_TOKENS`.

Structured output: `response_format: json_schema` when the model advertises it, otherwise JSON-in-prompt + Pydantic validation + one repair retry.

## 7. Dependency compatibility notes

* `fastmcp==3.4.13` (not 4.x): fastmcp 4.x requires `mcp>=2`, while `langchain-mcp-adapters==0.3.2` requires `mcp<2`. Upgrade both together once the adapter supports mcp 2.
* Python 3.12 pinned in Docker (system Python on dev box is 3.14; some native wheels lag).
* `ragas` not used: heavy dependency tree for a 1 GB-class host; we implement the same metrics (context precision/recall, faithfulness, answer relevance via OpenRouter judge) in `eval/`.

## 8. Milestones

1. **Foundation** — config, logging, DB models + Alembic, auth (OIDC + dev), RBAC, audit, Compose. *Gate:* ruff/mypy/pytest, `/health`, 401/403 checks, real OpenRouter call.
2. **GitHub + indexing** — client, repo ACL, parsers, incremental SHA tracking. *Gate:* real repo listing + tree.
3. **RAG** — chunking, embeddings, Qdrant, hybrid, rerank, citations, quality test.
4. **MCP** — 18 tools, signed context, client wired in, dynamic discovery test.
5. **Agents** — supervisor + 8 specialists, approval flow, persisted state.
6. **Frontend** — 10 pages, OIDC, role-aware UI, AppTest.
7. **Quality & deploy** — eval set, regression/security tests, CI, docs, HF Spaces + Streamlit Cloud guide.
