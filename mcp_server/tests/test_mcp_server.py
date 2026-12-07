from __future__ import annotations

import time

import httpx
import jwt
import pytest

from backend.core.tokens import mint_context_token
from mcp_server.tests.conftest import REPO, SIGNING

REQUIRED = {
    "list_repositories",
    "get_repository_metadata",
    "get_branches",
    "get_directory_tree",
    "read_file",
    "search_code",
    "get_commit_history",
    "get_pull_requests",
    "get_pull_request_details",
    "get_workflow_runs",
    "get_workflow_run_logs",
    "get_issues",
    "search_indexed_repository",
    "retrieve_code_context",
    "analyse_stack_trace",
    "search_documentation",
    "retrieve_similar_incidents",
    "get_test_coverage_report",
}


async def test_dynamic_discovery_lists_all_required_tools_and_schemas(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    assert REQUIRED <= set(box.names())
    assert "post_issue_comment" not in box.names()  # write tools off by default
    specs = {s["function"]["name"]: s["function"] for s in box.openai_specs()}
    assert specs["read_file"]["parameters"]["required"] == ["repo", "path", "ref"]
    assert specs["get_branches"]["parameters"]["properties"]["limit"]["maximum"] == 100
    assert all(len(s["description"]) > 20 for s in specs.values())


async def test_allowlist_filters_tools_per_agent(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    names = {s["function"]["name"] for s in box.openai_specs({"search_indexed_repository"})}
    assert names == {"search_indexed_repository"}
    r = await box.call("read_file", {"repo": REPO, "path": "a", "ref": "main"}, allow={"search_indexed_repository"})
    assert not r.ok and "not available" in r.error


async def test_http_requires_valid_signed_context(mcp_url, settings):
    h = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert httpx.post(f"{mcp_url}/mcp", json=body, headers=h).status_code == 401
    assert httpx.post(f"{mcp_url}/mcp", json=body, headers={**h, "x-devpilot-context": "garbage"}).status_code == 401
    expired = jwt.encode(
        {"iss": "devpilot-internal", "sub": "u", "role": "ADMIN", "repos": [REPO], "exp": int(time.time()) - 5},
        SIGNING,
        algorithm="HS256",
    )
    assert httpx.post(f"{mcp_url}/mcp", json=body, headers={**h, "x-devpilot-context": expired}).status_code == 401
    wrong = jwt.encode(
        {"iss": "devpilot-internal", "sub": "u", "role": "ADMIN", "repos": [REPO], "exp": int(time.time()) + 99},
        "w" * 40,
        algorithm="HS256",
    )
    assert httpx.post(f"{mcp_url}/mcp", json=body, headers={**h, "x-devpilot-context": wrong}).status_code == 401
    ok = mint_context_token(settings, user_id="u", email="e@t.co", role="VIEWER", repos=[REPO], trace_id="t")
    assert httpx.post(f"{mcp_url}/mcp", json=body, headers={**h, "x-devpilot-context": ok}).status_code != 401


async def test_repo_acl_enforced_inside_tool(mcp_url, box_factory):
    box = await box_factory(mcp_url, repos=[REPO])
    r = await box.call("search_indexed_repository", {"repo": "other/secret", "query": "anything"})
    assert not r.ok and r.error.startswith("forbidden")
    none = await box_factory(mcp_url, repos=[])
    r = await none.call("search_indexed_repository", {"repo": REPO, "query": "path traversal"})
    assert not r.ok and r.error.startswith("forbidden")


async def test_role_enforced_inside_tool(mcp_url, box_factory):
    viewer = await box_factory(mcp_url, role="VIEWER")
    r = await viewer.call(
        "request_approval",
        {"repo": REPO, "action": "post_issue_comment", "params": {"number": 1, "body": "x"}, "rationale": "because"},
    )
    assert not r.ok and "requires role DEVELOPER" in r.error
    dev = await box_factory(mcp_url, role="DEVELOPER")
    r = await dev.call(
        "request_approval",
        {
            "repo": REPO,
            "action": "post_issue_comment",
            "params": {"number": 1, "body": "hello"},
            "rationale": "because",
        },
    )
    assert r.ok and r.data["status"] == "pending" and "disabled" in r.data["message"]


async def test_input_validation(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    for args in ({"repo": "not-a-repo"}, {"repo": REPO, "limit": 100000}, {"repo": "a/b/c"}):
        r = await box.call("get_branches", args)
        assert not r.ok, args
    r = await box.call("analyse_stack_trace", {"repo": REPO, "stack_trace": "short"})
    assert not r.ok
    r = await box.call("read_file", {"repo": REPO, "path": "../../etc/passwd", "ref": "main"})
    assert not r.ok  # rejected before any network call (no GITHUB_TOKEN in this server)


async def test_search_returns_cited_hits(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    r = await box.call(
        "search_indexed_repository", {"repo": REPO, "query": "how is path traversal rejected", "top_k": 3}
    )
    assert r.ok, r.error
    top = r.data["hits"][0]
    assert top["path"] == "backend/core/safety.py" and top["commit_sha"].startswith("c0ffee") and top["start_line"] > 0
    ctx = await box.call("retrieve_code_context", {"repo": REPO, "target": "safe_repo_path"})
    assert ctx.ok and ctx.data["found"] and "def safe_repo_path" in ctx.data["chunks"][0]["text"]


async def test_stack_trace_maps_frames_to_indexed_files(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    trace = (
        'Traceback (most recent call last):\n  File "/srv/app/backend/services/stacktrace.py", line 40, in parse_stack_trace\n    x = 1\n'
        '  File "/usr/lib/python3.12/json/decoder.py", line 355, in raw_decode\nValueError: boom 42'
    )
    r = await box.call("analyse_stack_trace", {"repo": REPO, "stack_trace": trace})
    assert r.ok, r.error
    d = r.data
    assert d["exception"] == "ValueError" and d["language"] == "python"
    assert d["frames"][0]["in_repo"] and d["frames"][0]["repo_path"] == "backend/services/stacktrace.py"
    assert not d["frames"][1]["in_repo"]
    assert d["root_frame_index"] == 0 and "parse_stack_trace" in d["frames"][0]["symbol"] and d["frames"][0]["context"]


async def test_untrusted_output_is_redacted_and_injection_flagged(mcp_url, box_factory):
    box = await box_factory(mcp_url)
    r = await box.call("retrieve_code_context", {"repo": REPO, "target": "evil.py"})
    assert r.ok and r.data["found"]
    blob = str(r.data)
    assert "AKIAABCDEFGHIJKLMNOP" not in blob and "[REDACTED]" in blob
    assert r.data["untrusted"] is True and r.data["injection_signals"]


async def test_write_tool_requires_bound_approval(mcp_write_url, box_factory):
    box = await box_factory(mcp_write_url)
    assert "post_issue_comment" in box.names()
    args = {"repo": REPO, "number": 1, "body": "hello", "approval_id": "does-not-exist"}
    r = await box.call("post_issue_comment", args)
    assert not r.ok and "approved approval" in r.error
    # a pending (not yet approved) approval is still refused
    req = await box.call(
        "request_approval",
        {
            "repo": REPO,
            "action": "post_issue_comment",
            "params": {"number": 1, "body": "hello"},
            "rationale": "needs reply",
        },
    )
    assert req.ok
    r = await box.call("post_issue_comment", {**args, "approval_id": req.data["approval_id"]})
    assert not r.ok and "approved approval" in r.error


@pytest.mark.parametrize("name", sorted(REQUIRED))
async def test_every_required_tool_has_typed_output_schema(mcp_url, name):
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    from backend.core.config import Settings

    s = Settings(
        devpilot_env="test", auth_mode="dev", dev_auth_secret="x" * 40, internal_signing_key=SIGNING, _env_file=None
    )
    tok = mint_context_token(s, user_id="u", email="e@t.co", role="VIEWER", repos=[REPO], trace_id="t")
    async with Client(StreamableHttpTransport(f"{mcp_url}/mcp", headers={"X-DevPilot-Context": tok})) as c:
        tools = {t.name: t for t in await c.list_tools()}
    assert tools[name].outputSchema and tools[name].inputSchema.get("properties") is not None
