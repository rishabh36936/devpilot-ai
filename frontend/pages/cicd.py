from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import charts
from frontend.components.chat_stream import run_stream
from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError

ICON = {"success": "🟢", "failure": "🔴", "cancelled": "⚪", "skipped": "⚪", "timed_out": "🟠"}


def render() -> None:
    sess = bootstrap("CI/CD Intelligence")
    repo, branch = repo_picker(sess)
    if not repo:
        st.info("Connect a repository first.")
        return
    c1, c2 = st.columns(2)
    br = c1.text_input("Branch filter (empty = all)", value="", key="ci_branch")
    status = c2.selectbox("Status", ["", "failure", "success", "in_progress", "cancelled"], key="ci_status")
    try:
        runs = sess.api.ci_runs(repo, br, status, 30)
    except ApiError as e:
        st.error(e.user_message())
        return
    if not runs:
        st.info("No workflow runs found. (This repository may not use GitHub Actions.)")
        return
    ok = sum(1 for r in runs if r["conclusion"] == "success")
    bad = sum(1 for r in runs if r["conclusion"] == "failure")
    a, b, c = st.columns(3)
    a.metric("Runs shown", len(runs))
    b.metric("Succeeded", ok)
    c.metric("Failed", bad)
    st.plotly_chart(charts.run_outcomes_chart(runs), use_container_width=True)
    df = pd.DataFrame(runs)
    df["result"] = [ICON.get(r["conclusion"] or "", "🟡") + " " + (r["conclusion"] or r["status"]) for r in runs]
    st.dataframe(
        df[["id", "name", "result", "branch", "event", "head_sha", "created_at"]].assign(
            head_sha=df["head_sha"].str[:8]
        ),
        hide_index=True,
        use_container_width=True,
    )
    pick = st.selectbox(
        "Run",
        [r["id"] for r in runs],
        format_func=lambda i: next(
            f"#{r['run_number']} {r['name']} · {r['conclusion'] or r['status']} · {r['created_at'][:10]}"
            for r in runs
            if r["id"] == i
        ),
        key="ci_pick",
    )
    try:
        detail = sess.api.ci_run(repo, int(pick))
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "job": j["name"],
                        "status": j["status"],
                        "conclusion": j["conclusion"],
                        "failed steps": ", ".join(s["name"] for s in j["steps"] if s["conclusion"] == "failure"),
                    }
                    for j in detail["jobs"]
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
    except ApiError as e:
        st.error(e.user_message())
    can_dev = sess.is_at_least("DEVELOPER")
    if st.button("🔎 Analyse this run with AI", type="primary", disabled=not can_dev, key="ci_go"):
        run_stream(
            sess.api,
            {"message": "Analyse this run.", "repo": repo, "branch": branch, "mode": "ci", "run_id": int(pick)},
        )
    if not can_dev:
        st.caption("AI analysis requires the DEVELOPER role.")
    with st.expander("Past analysed failures (incident memory)"):
        try:
            inc = sess.api.incidents(repo)
            if inc:
                st.dataframe(pd.DataFrame(inc), hide_index=True, use_container_width=True)
            else:
                st.caption("None yet.")
        except ApiError as e:
            st.error(e.user_message())


render()
