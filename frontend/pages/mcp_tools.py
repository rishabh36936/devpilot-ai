from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError
from frontend.styles.theme import section


def render() -> None:
    sess = bootstrap("MCP Tools", subtitle="Tools are discovered dynamically from the MCP server, not a static list.")
    try:
        health = sess.api.mcp_health()
        tools = sess.api.mcp_tools()
    except ApiError as e:
        st.error(e.user_message())
        return
    st.markdown(
        f"MCP server: <span class='dp-pill {'ok' if health['status'] == 'ok' else 'bad'}'>{health['status']}</span> "
        f"<span class='dp-pill {'warn' if health.get('write_tools') else 'ok'}'>write tools {'ENABLED' if health.get('write_tools') else 'disabled'}</span>",
        unsafe_allow_html=True,
    )
    st.caption(f"{len(tools)} tools available.")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "tool": t["name"],
                    "used by agents": ", ".join(t["used_by"]) or "—",
                    "description": t["description"][:140],
                }
                for t in tools
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    sel = st.selectbox("Inspect tool", [t["name"] for t in tools], key="mcp_sel")
    tool = next(t for t in tools if t["name"] == sel)
    st.markdown(tool["description"])
    st.json(tool["input_schema"], expanded=False)
    section("Try a tool")
    if not sess.is_at_least("DEVELOPER"):
        st.info("Invoking tools directly requires the DEVELOPER role (the backend enforces this).")
        return
    repo, _ = repo_picker(sess)
    if not repo:
        return
    raw = st.text_area("Arguments (JSON, without `repo`)", value="{}", key="mcp_args", height=100)
    if st.button("Call tool", type="primary", key="mcp_call"):
        try:
            args = json.loads(raw)
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except ValueError as e:
            st.error(f"Invalid JSON: {e}")
            return
        try:
            res = sess.api.mcp_call(repo, sel, args)
        except ApiError as e:
            st.error(e.user_message())
            return
        (st.success if res["ok"] else st.error)(
            f"{'OK' if res['ok'] else 'ERROR'} · {res['duration_ms']} ms"
            + (f" · {res['error']}" if res["error"] else "")
        )
        if res["ok"]:
            st.json(res["data"], expanded=2)


render()
