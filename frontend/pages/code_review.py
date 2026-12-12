from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.chat_stream import run_stream
from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError


def render() -> None:
    sess = bootstrap("Code Review", subtitle="Pick a pull request for a grounded, read-only review.")
    repo, branch = repo_picker(sess)
    if not repo:
        st.info("Connect a repository first.")
        return
    can_dev = sess.is_at_least("DEVELOPER")
    state = st.radio("Pull requests", ["open", "closed", "all"], horizontal=True, key="pr_state")
    prs: list[dict] = []
    if can_dev:
        try:
            res = sess.api.mcp_call(repo, "get_pull_requests", {"state": state, "limit": 30})
            if res["ok"]:
                prs = res["data"]["pull_requests"]
            else:
                st.error(res["error"])
        except ApiError as e:
            st.error(e.user_message())
    else:
        st.info(
            "Listing pull requests through the tool layer requires the DEVELOPER role. You can still paste a PR number below."
        )
    num: int | None = None
    if prs:
        st.dataframe(
            pd.DataFrame(prs)[["number", "title", "author", "state", "head", "base", "draft"]],
            hide_index=True,
            width="stretch",
        )
        num = st.selectbox(
            "Pull request",
            [p["number"] for p in prs],
            format_func=lambda n: f"#{n} {next(p['title'] for p in prs if p['number'] == n)[:70]}",
            key="pr_pick",
        )
    elif can_dev:
        st.caption("No pull requests found for this filter.")
    manual = st.number_input("…or PR number", min_value=0, step=1, value=0, key="pr_manual")
    num = int(manual) if manual else num
    note = st.text_input("Focus (optional)", placeholder="security and error handling", key="pr_note")
    if st.button("Run review", type="primary", disabled=not num, key="pr_go"):
        run_stream(
            sess.api,
            {
                "message": note or "Review this pull request.",
                "repo": repo,
                "branch": branch,
                "mode": "review",
                "pr_number": int(num or 0),
            },
        )


render()
