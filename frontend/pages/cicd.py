from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.analysis_common import split_repo, target_picker
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import empty_state, kpi_row, section

PRIORITY_STATE = {"critical": "bad", "high": "bad", "medium": "warn", "low": "", "info": ""}


def _fmt_s(v: float | None) -> str:
    if v is None:
        return "not measurable"
    if v >= 3600:
        return f"{v / 3600:.1f} h"
    if v >= 60:
        return f"{v / 60:.1f} min"
    return f"{v:.0f} s"


def _pct(v: float | None) -> str:
    return "not measurable" if v is None else f"{v:.1f}%"


def _load(sess, repo: str, branch: str, limit: int) -> dict | None:
    owner, name = split_repo(repo)
    try:
        with st.spinner("Reading Actions runs and workflow files from GitHub"):
            return sess.api.request(
                "POST", f"/analysis/{owner}/{name}/ci-report", json_body={"branch": branch, "limit": limit}, timeout=300
            )
    except ApiError as e:
        st.error(e.user_message())
        return None


def _show(rep: dict) -> None:
    if not rep.get("has_ci"):
        st.markdown(
            empty_state("", "No CI configured", rep.get("message", "No GitHub Actions workflows were found.")),
            unsafe_allow_html=True,
        )
        return
    m = rep.get("metrics")
    if m is None:
        st.info(rep.get("message", "No runs found."))
        st.caption("Workflows found: " + ", ".join(rep.get("workflows", [])))
    else:
        dep = m["deploy_frequency"]
        kpi_row(
            [
                {
                    "label": "Success rate",
                    "value": _pct(m["success"]["rate"]),
                    "sub": f"{m['success']['succeeded']} of {m['success']['completed']} completed",
                },
                {
                    "label": "Median duration",
                    "value": _fmt_s(m["duration"]["median_s"]),
                    "sub": f"p90 {_fmt_s(m['duration']['p90_s'])}",
                },
                {
                    "label": "Median queue",
                    "value": _fmt_s(m["queue"]["median_s"]),
                    "sub": f"p90 {_fmt_s(m['queue']['p90_s'])}",
                },
                {
                    "label": "Deploys per week",
                    "value": "—" if dep["per_week"] is None else f"{dep['per_week']:.1f}",
                    "sub": dep["note"][:60],
                },
                {"label": "MTTR", "value": _fmt_s(m["mttr"]["median_s"]), "sub": f"{m['mttr']['samples']} recoveries"},
            ]
        )
        st.caption(
            f"Runs analysed: {rep.get('runs_analysed')} · jobs fetched for {rep.get('jobs_analysed_for_runs')} runs · "
            f"logs analysed for {rep.get('logs_analysed')} failed runs · default branch {rep.get('default_branch')}"
        )
        trend = pd.DataFrame(m["duration_trend"])
        if not trend.empty:
            section("Duration trend", "Median run duration per day (approximate, see notes)")
            st.line_chart(trend.set_index("day")[["median_s"]], height=220)
        left, right = st.columns(2)
        with left:
            section("Flaky workflows", "Same commit both failed and passed")
            flaky = pd.DataFrame(m["flaky"])
            st.dataframe(flaky, hide_index=True, width="stretch") if not flaky.empty else st.caption("None detected.")
        with right:
            section("Slowest jobs", "Median job duration")
            slow = pd.DataFrame(m["slowest_jobs"])
            st.dataframe(slow, hide_index=True, width="stretch") if not slow.empty else st.caption("No job timings.")
        section(
            "Failure groups",
            "Grouped by root-cause signature when logs were analysed, otherwise by failing job and step",
        )
        groups = pd.DataFrame(m["failure_groups"])
        st.dataframe(groups, hide_index=True, width="stretch") if not groups.empty else st.caption("No failed runs.")
        section("Measurement notes", "")
        for label, key in (("Lead time", "lead_time"), ("Deployment frequency", "deploy_frequency"), ("MTTR", "mttr")):
            st.caption(f"{label}: {m[key].get('note', '')}")
    section("Workflow lint", "Checked against the workflow files on the default branch")
    lint = rep.get("lint", [])
    if lint:
        st.dataframe(
            pd.DataFrame(lint)[["severity", "rule", "path", "line", "title", "confidence"]],
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("No lint findings.")
    section("Prioritised recommendations", "Each item cites the measurement or workflow line it came from")
    for r in rep.get("recommendations", []):
        st.markdown(
            f"<span class='dp-status {PRIORITY_STATE.get(r['priority'], '')}'>{r['priority']}</span> **{r['action']}**  \n{r['evidence']}",
            unsafe_allow_html=True,
        )
    for item in rep.get("not_analysed", []):
        st.caption(item)


def render() -> None:
    sess = bootstrap(
        "CI/CD Intelligence", subtitle="Run health, flakiness, timing and workflow lint from real GitHub Actions data."
    )
    repo, branch = target_picker(sess, "ci")
    if not repo or not branch:
        st.info("Connect and index a repository first, or enter owner/name above.")
        return
    c1, c2 = st.columns([3, 1])
    limit = c2.number_input("Runs", min_value=5, max_value=100, value=60, key="ci_limit")
    if c1.button("Analyse CI", type="primary", key="ci_go"):
        st.session_state["ci_report"] = _load(sess, repo, branch, int(limit))
    rep = st.session_state.get("ci_report")
    if rep is None:
        st.info("Run the analysis to read this repository's workflows and recent runs.")
    else:
        _show(rep)


render()
