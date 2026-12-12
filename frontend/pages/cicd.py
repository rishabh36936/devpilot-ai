from __future__ import annotations

import re
from collections import Counter

import pandas as pd
import streamlit as st

from frontend.components import charts
from frontend.components.chat_stream import run_stream
from frontend.components.layout import bootstrap
from frontend.components.repo_picker import repo_picker
from frontend.services.api_client import ApiError

STATUS_LABELS = {"": "All statuses", "failure": "Failed", "success": "Succeeded", "in_progress": "In progress", "cancelled": "Cancelled"}
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

# (label, bucket, accent colour). Accents match charts.OUTCOME_COLORS.
_KPI = [
    ("Succeeded", "success", "#34d399"),
    ("Failed", "failure", "#f87171"),
    ("Cancelled", "cancelled", "#fbbf24"),
    ("Skipped", "skipped", "#94a3b8"),
    ("Other", "other", "#60a5fa"),
]

_CSS = """
<style>
.dp-ci-row { display:flex; flex-wrap:wrap; gap:12px; margin:4px 0 8px 0; }
.dp-ci-kpi { flex:1 1 120px; min-width:110px; background:#111827; border:1px solid #334155;
  border-radius:12px; padding:12px 14px; }
.dp-ci-kpi .lbl { color:#cbd5e1; font-size:0.85rem; font-weight:600; }
.dp-ci-kpi .val { color:#f8fafc; font-size:1.9rem; font-weight:700; line-height:1.15; margin-top:4px;
  font-variant-numeric:tabular-nums; }
</style>
"""


def _kpi_html(total: int, counts: Counter) -> str:
    """Metric cards as plain HTML with explicit colours, so contrast does not depend on the theme."""
    cards = [f"<div class='dp-ci-kpi'><div class='lbl'>Runs</div><div class='val'>{total}</div></div>"]
    for label, bucket, accent in _KPI:
        cards.append(
            f"<div class='dp-ci-kpi' style='border-top:3px solid {accent}'>"
            f"<div class='lbl'>{label}</div><div class='val'>{counts[bucket]}</div></div>"
        )
    return _CSS + "<div class='dp-ci-row'>" + "".join(cards) + "</div>"


def _text(v: object) -> str:
    """GitHub sends null for some run fields (name, branch). Every display path goes through here."""
    return "" if v is None else str(v)


def _short(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _outcome(r: dict) -> str:
    return _text(r.get("conclusion")) or _text(r.get("status")) or "unknown"


def _clean(run: dict) -> dict:
    return {
        **run,
        "name": _text(run.get("name")) or f"run {run.get('id')}",
        "branch": _text(run.get("branch")),
        "event": _text(run.get("event")),
        "head_sha": _text(run.get("head_sha")),
        "created_at": _text(run.get("created_at")),
        "conclusion": _text(run.get("conclusion")),
        "status": _text(run.get("status")),
    }


def render() -> None:
    sess = bootstrap("CI/CD Intelligence")
    try:
        connected = [r["full_name"] for r in sess.api.list_repos()]
    except ApiError as e:
        st.error(e.user_message())
        return
    picked, branch = repo_picker(sess)
    typed = st.text_input(
        "Or any public repository (owner/name)",
        key="ci_repo_typed",
        placeholder="octocat/Hello-World",
        help="Run history is readable for public repos without connecting them. AI analysis needs a connected repo.",
    ).strip()
    if typed and not _REPO_RE.match(typed):
        st.error("Use the form owner/name, for example octocat/Hello-World.")
        return
    repo = typed or picked
    if not repo:
        st.info("Connect a repository in Repository Explorer, or type a public repository above.")
        return
    is_connected = repo in connected
    c1, c2 = st.columns(2)
    br = c1.text_input("Branch filter (empty = all)", value="", key="ci_branch").strip()
    status = c2.selectbox(
        "Status", list(STATUS_LABELS), format_func=STATUS_LABELS.__getitem__, key="ci_status"
    )
    try:
        runs = [_clean(r) for r in sess.api.ci_runs(repo, br, status, 30)]
    except ApiError as e:
        st.error(e.user_message())
        return
    if not runs:
        if br or status:
            st.info("No workflow runs match these filters.")
        else:
            st.info("This repository has no workflow runs yet (GitHub Actions may be unused or disabled).")
        return
    counts = Counter(charts.outcome_bucket(r) for r in runs)
    st.markdown(_kpi_html(len(runs), counts), unsafe_allow_html=True)
    skipped = counts["skipped"]
    if skipped:
        hide = st.toggle(
            f"Hide skipped runs ({skipped} of {len(runs)})",
            value=skipped * 2 > len(runs),  # on by default when most runs are skipped
            key="ci_hide_skipped",
        )
    else:
        hide = False
    shown = [r for r in runs if not (hide and charts.outcome_bucket(r) == "skipped")]
    if not shown:
        st.info("Every run in this list is skipped. Turn off 'Hide skipped runs' to see them.")
        return
    if hide:
        st.caption(f"Showing {len(shown)} of {len(runs)} runs. Turn the toggle off to include skipped runs.")
    st.plotly_chart(charts.run_outcomes_chart(shown), width="stretch")
    table = pd.DataFrame(
        {
            "workflow": [f"#{r.get('run_number') or '?'} {_short(r['name'], 26)}" for r in shown],
            "result": [_outcome(r) for r in shown],
            "branch · event": [
                " · ".join(p for p in (_short(r["branch"], 16), _short(r["event"], 12)) if p) or "-" for r in shown
            ],
            "created": [r["created_at"][:16].replace("T", " ") for r in shown],
        }
    )
    st.dataframe(table, hide_index=True, width="stretch")
    by_id = {r["id"]: r for r in shown}
    pick = st.selectbox(
        "Run",
        list(by_id),
        format_func=lambda i: (
            f"#{by_id[i].get('run_number') or '?'} {by_id[i]['name']} · {_outcome(by_id[i])} · "
            f"{by_id[i]['created_at'][:10] or 'no date'}"
        ),
        key="ci_pick",
    )
    try:
        detail = sess.api.ci_run(repo, int(pick))
        job_rows = [
            {
                "job": _text(j.get("name")) or "unnamed job",
                "status": _text(j.get("status")),
                "conclusion": _text(j.get("conclusion")),
                "failed steps": ", ".join(
                    _text(s.get("name")) or f"step {s.get('number') or '?'}"
                    for s in (j.get("steps") or [])
                    if s.get("conclusion") == "failure"
                ),
            }
            for j in (detail.get("jobs") or [])
        ]
        if job_rows:
            st.dataframe(pd.DataFrame(job_rows), hide_index=True, width="stretch")
        else:
            st.caption("This run has no job records yet.")
    except ApiError as e:
        st.error(e.user_message())
    can_dev = sess.is_at_least("DEVELOPER")
    can_analyse = can_dev and is_connected
    if st.button("Analyse this run with AI", type="primary", disabled=not can_analyse, key="ci_go"):
        run_stream(
            sess.api,
            {
                "message": "Analyse this run.",
                "repo": repo,
                "branch": branch if repo == picked else "",
                "mode": "ci",
                "run_id": int(pick),
            },
        )
    if not can_dev:
        st.caption("AI analysis requires the DEVELOPER role.")
    elif not is_connected:
        st.caption("AI analysis needs this repository connected in Repository Explorer.")
    with st.expander("Past analysed failures (incident memory)"):
        try:
            inc = sess.api.incidents(repo)
            if inc:
                st.dataframe(pd.DataFrame(inc), hide_index=True, width="stretch")
            else:
                st.caption("None yet.")
        except ApiError as e:
            st.error(e.user_message())


render()
