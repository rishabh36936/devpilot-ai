# Module status: KB, MCP tools, usage (agent/kb-mcp-usage)

## Real (implemented and tested)
- Migration `infrastructure/alembic/versions/0004_kb_documents_mcp_servers_usage.py`: kb_documents, mcp_servers, llm_usage.provider/fallback/rate_limited.
- Per-user KB: `backend/api/kb_user.py` (/kb/me list, upload, URL add, retry, delete, hybrid search) and `backend/services/kb_user.py` (owner-scoped keys `user:<owner>:<name>`, SSRF-guarded URL fetch, dense + BM25 RRF with per-hit ranks).
- Legacy shared-library routes (`backend/api/kb.py`) hide user-owned keys and reject the reserved `user:` prefix.
- MCP servers: `backend/api/mcp_user.py` (built-in + own servers, owner-only, Developer to connect, public hosts only, call log in audit_log). User servers receive no DevPilot token.
- Usage: `backend/api/usage.py` and `services/usage.py::dashboard` (requests, tokens, provider/model/day, latency avg/p95, errors, fallbacks, 429 hits, per-user with ADMIN scope, free-tier budget flag, indexing job counts).
- LLM provider records fallback and 429 counts per call (`integrations/llm/openrouter.py`).

## Partial
- `frontend/pages/knowledge_base.py`, `mcp_tools.py`, `usage.py` are rewritten against the new api_client methods; AppTest renders them without exceptions (see verification). Not yet reviewed in a browser.
- `frontend/app.py` Documents entry removed (12 pages). `frontend/pages/documents.py` removal is in the working tree of this commit.

## Missing
- Built-in tool plain-language notes exist only for the six engineering tools registered in `mcp_server/tools/engineering_tools.py`; GitHub tools show a "no note yet" line.
- Built-in MCP server was not running in this environment: the MCP page shows the explicit unavailable error.
- Legacy shared library ask still runs over the shared collection only.

## Known gaps (not hidden)
- One Qdrant collection: isolation is by key prefix plus DB ownership and API filtering, not a Qdrant payload filter.
- Document indexing runs inside the request; there is no job queue, so queued/indexing states are transient.
- Rate-limit count only covers 429s that reach the model chain; 429s retried inside one model are not counted.
- Per-user MCP call output is stored in audit_log detail (redacted, truncated to 4000 chars), not a dedicated table.
- Cost is an estimate from the static price table.

## Commands and results
See the verification section appended below.
