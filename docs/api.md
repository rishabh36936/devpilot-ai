# API (prefix `/api/v1`, Bearer token required except `/health`)

`GET /health` · `GET /me` · `POST /auth/dev-login` (dev only) · `GET|POST /repos`, `/repos/connect` (owner/name or URL),
`/repos/{o}/{n}/{branches|tree|file|index|index-runs|index-status|indexed-files}` · `POST /rag/search` ·
`POST /chat/stream` (SSE: route, agent_start, tool_call, tool_result, retrieval, token, citations, approval_request, done) ·
`/chat/conversations*` · `/memory*` · `/approvals*` · `/ci/{o}/{n}/runs` · `/mcp/{health,tools,call}` · `/overview` · `/admin/*`.
Interactive docs at `/docs` outside production. Errors: `{error, message, trace_id}`; 401 unauthenticated, 403 forbidden.
