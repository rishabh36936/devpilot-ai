# MCP design

`mcp_server/` is an independent FastMCP process (`python -m mcp_server.server`, streamable HTTP). 19 tools:
12 GitHub (list_repositories … get_issues) + 7 engineering (search_indexed_repository, retrieve_code_context,
analyse_stack_trace, search_documentation, retrieve_similar_incidents, get_test_coverage_report, …).
Agents obtain tools through `langchain-mcp-adapters` discovery at run start (`mcp_ready` event lists them); there are
no direct Python calls to tool implementations. Per-agent allowlists are enforced client-side; the model cannot choose
the repo (bound by the run).

Every call carries a short-lived **signed context token** (user, role, allowed repos). The server re-checks repo ACL and
role on **every invocation** (`mcp_server/guard.py`), validates inputs, applies timeouts, and redacts secrets in outputs.
Read-only by default. Write tools register only with `ENABLE_WRITE_TOOLS=true` and require an approval id bound to the
exact parameters (approve → execute in UI/API). Nothing here can push, merge, run workflows or deploy.
