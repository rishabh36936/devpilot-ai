"""MCP Tools: connected servers, their tools and resources, a tool runner, and the call log.

The built-in DevPilot server is discovered at runtime. Servers you connect are contacted without DevPilot credentials.
Explanations are written only for tools the built-in server really registers; any other tool says it has no note.
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError

# Plain-language notes and an example call, keyed by the tool name the built-in server registers.
NOTES: dict[str, dict[str, str]] = {
    "search_indexed_repository": {
        "what": "Searches the repository's indexed code (keyword and meaning) and returns matching chunks.",
        "example": '{"query": "where is the signature expiry checked?"}',
    },
    "retrieve_code_context": {
        "what": "Returns the code around a file or symbol so an answer can quote it.",
        "example": '{"path": "backend/core/tokens.py"}',
    },
    "analyse_stack_trace": {
        "what": "Reads a stack trace and points at the most likely failing files and frames.",
        "example": '{"trace": "Traceback ... ValueError: bad token"}',
    },
    "search_documentation": {
        "what": "Searches the repository's documentation files.",
        "example": '{"query": "deployment steps"}',
    },
    "retrieve_similar_incidents": {
        "what": "Finds past CI or bug incidents with a similar error signature.",
        "example": '{"signature": "test_login: AssertionError"}',
    },
    "get_test_coverage_report": {
        "what": "Reads the stored test coverage report for a ref.",
        "example": '{"ref": "main"}',
    },
}


def _tool_note(name: str) -> str:
    note = NOTES.get(name)
    if note is None:
        return "No plain-language note has been written for this tool yet. The server description is shown below."
    return note["what"]


def _example(name: str) -> str:
    note = NOTES.get(name)
    return note["example"] if note else "{}"


def _connect_form(sess) -> None:
    if not sess.is_at_least("DEVELOPER"):
        st.caption("Connecting your own MCP server needs the Developer role.")
        return
    with st.expander("Connect an MCP server"):
        name = st.text_input("Name", key="mcp_new_name", max_chars=100)
        url = st.text_input("Streamable HTTP URL", key="mcp_new_url", placeholder="https://tools.example.com/mcp")
        st.caption("Private, loopback and link-local addresses are refused. DevPilot credentials are not sent.")
        if st.button("Connect", disabled=not (name.strip() and url.strip()), key="mcp_new_go"):
            try:
                sess.api.mcp_connect(name.strip(), url.strip())
                st.success("Server connected.")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())


def _servers_section(sess) -> list[dict]:
    try:
        servers = sess.api.mcp_servers()
    except ApiError as e:
        st.error(e.user_message())
        return []
    st.dataframe(
        pd.DataFrame([{"name": s["name"], "kind": s["kind"], "url": s["url"] or "(built in)"} for s in servers]),
        hide_index=True,
        width="stretch",
    )
    _connect_form(sess)
    own = [s for s in servers if s["kind"] == "user"]
    if own and sess.is_at_least("DEVELOPER"):
        labels = {s["name"]: s["id"] for s in own}
        pick = st.selectbox("Remove one of your servers", list(labels), key="mcp_rm_pick")
        if st.button("Remove server", key="mcp_rm_go"):
            try:
                sess.api.mcp_remove(labels[pick])
                st.success("Server removed.")
                st.rerun()
            except ApiError as e:
                st.error(e.user_message())
    return servers


def _tool_section(sess, server: dict) -> None:
    sid = server["id"]
    try:
        listing = sess.api.mcp_server_tools(sid)
    except ApiError as e:
        st.error(e.user_message())
        return
    tools = listing["tools"]
    if not tools:
        st.info("This server reports no tools.")
    else:
        st.dataframe(
            pd.DataFrame([{"tool": t["name"], "what it does": _tool_note(t["name"])} for t in tools]),
            hide_index=True,
            width="stretch",
        )
        names = [t["name"] for t in tools]
        pick = st.selectbox("Inspect a tool", names, key=f"mcp_tool_{sid}")
        tool = next(t for t in tools if t["name"] == pick)
        st.write(tool["description"] or "No description from the server.")
        if pick not in NOTES:
            st.caption("No plain-language note exists for this tool.")
        st.markdown("**Input schema**")
        st.json(tool["input_schema"], expanded=False)
        st.markdown("**Example arguments**")
        st.code(_example(pick), language="json")
        _run_tool(sess, server, pick)
    st.markdown("**Resources**")
    if listing["resources_supported"]:
        if listing["resources"]:
            st.dataframe(pd.DataFrame(listing["resources"]), hide_index=True, width="stretch")
        else:
            st.info("This server exposes no resources.")
    else:
        st.info("Resources are unavailable: this server does not implement resource listing.")


def _run_tool(sess, server: dict, tool: str) -> None:
    if not sess.is_at_least("DEVELOPER"):
        st.caption("Running tools needs the Developer role.")
        return
    repo = ""
    if server["kind"] == "builtin":
        repo, _ = repo_picker(sess, key=f"mcp_repo_{tool}")
        if not repo:
            st.info("Built-in tools run against a repository. Pick one to continue.")
            return
    raw = st.text_area("Arguments (JSON object)", value=_example(tool), key=f"mcp_args_{tool}", height=100)
    if not st.button("Run tool", type="primary", key=f"mcp_run_{tool}"):
        return
    try:
        args = json.loads(raw)
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
    except ValueError as e:
        st.error(f"Invalid JSON: {e}")
        return
    try:
        out = sess.api.mcp_server_call(server["id"], tool, args, repo)
    except ApiError as e:
        st.error(e.user_message())
        return
    label = f"{'OK' if out['ok'] else 'ERROR'} · {out['latency_ms']} ms"
    (st.success if out["ok"] else st.error)(label + (f" · {out['error']}" if out["error"] else ""))
    if out["ok"] and isinstance(out["output"], (dict, list)):
        st.json(out["output"], expanded=2)
    elif out["ok"]:
        st.code(str(out["output"]))


def _log_section(sess) -> None:
    try:
        calls = sess.api.mcp_call_log(50)
    except ApiError as e:
        st.error(e.user_message())
        return
    if not calls:
        st.info("No tool calls have been logged yet.")
        return
    st.dataframe(pd.DataFrame(calls)[["at", "server", "tool", "ok", "latency_ms"]], hide_index=True, width="stretch")
    for c in calls[:20]:
        with st.expander(f"{c['at']} · {c['tool']} · {'ok' if c['ok'] else 'error'} · {c['latency_ms']} ms"):
            st.markdown("**Input**")
            st.code(c["input"] or "(none)", language="json")
            st.markdown("**Output**")
            st.code(c["output"] or c["error"] or "(none)")


def render() -> None:
    sess = bootstrap(
        "MCP Tools",
        subtitle="Servers, their tools and resources, a runner, and the call log. Tools are discovered at runtime.",
    )
    tab_servers, tab_log = st.tabs(["Servers and tools", "Call log"])
    with tab_servers:
        servers = _servers_section(sess)
        if servers:
            labels = {s["name"]: s for s in servers}
            pick = st.selectbox("Server", list(labels), key="mcp_server_pick")
            _tool_section(sess, labels[pick])
    with tab_log:
        _log_section(sess)


render()
