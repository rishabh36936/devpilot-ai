from __future__ import annotations

import re

import streamlit as st

from frontend.components.analysis_common import findings_markdown, split_repo, target_picker
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import section

CATEGORIES = ["correctness", "security", "performance", "readability", "tests"]
SEVERITIES = ["critical", "high", "medium", "low", "info"]
_PR_URL = re.compile(r"github\.com/(?P<o>[\w.-]+)/(?P<n>[\w.-]+)/pull/(?P<num>\d+)")
VERDICT_STATE = {"ready": "ok", "ready with notes": "ok", "changes suggested": "warn", "not ready": "bad"}


def _parse_pr(text: str, repo: str) -> tuple[int | None, str]:
    """Accept a PR number or a PR URL. A URL for another repository is rejected, not reviewed."""
    text = text.strip()
    if text.isdigit():
        return int(text), ""
    m = _PR_URL.search(text)
    if not m:
        return None, "Enter a PR number or a URL like https://github.com/owner/name/pull/123"
    if f"{m['o']}/{m['n']}".lower() != repo.lower():
        return None, f"That PR belongs to {m['o']}/{m['n']}. Select that repository first."
    return int(m["num"]), ""


def _run_review(sess, repo: str, body: dict) -> dict | None:
    owner, name = split_repo(repo)
    try:
        with st.spinner("Reviewing"):
            return sess.api.request("POST", f"/analysis/{owner}/{name}/review", json_body=body, timeout=300)
    except ApiError as e:
        st.error(e.user_message())
        return None


def _show(res: dict, repo: str) -> None:
    if res.get("error"):
        st.error(res["error"])
        return
    verdict = res.get("verdict", "")
    state = VERDICT_STATE.get(verdict, "")
    st.markdown(f"<span class='dp-status {state}'>Merge readiness: {verdict}</span>", unsafe_allow_html=True)
    st.write(res.get("verdict_reason", ""))
    summary = res.get("summary", {})
    st.caption(
        f"Files: {len(res.get('files', []))}  |  added lines: {res.get('added_lines', 0)}  |  "
        f"removed lines: {res.get('removed_lines', 0)}  |  "
        + "  |  ".join(f"{s}: {summary.get(s, 0)}" for s in SEVERITIES)
    )
    comments = res.get("comments", [])
    cats = st.multiselect("Category", CATEGORIES, default=CATEGORIES, key="cr_cat")
    sevs = st.multiselect("Severity", SEVERITIES, default=SEVERITIES, key="cr_sev")
    shown = [c for c in comments if c["category"] in cats and c["severity"] in sevs]
    if not comments:
        st.info("No rule fired on the added lines. This is not a guarantee: the rule set is small. Read the diff.")
    elif not shown:
        st.caption("No comments match these filters.")
    for c in shown:
        loc = f"{c['path']}:{c['line']}" if c["line"] else f"{c['path']} (file level)"
        with st.expander(f"[{c['severity']}] {c['category']}  {loc}  {c['title']}"):
            st.write(c["body"])
            st.caption(f"Confidence {c['confidence']} | Source {c['source']}")
            if c.get("snippet"):
                st.code(c["snippet"], language="text")
            if c.get("suggested_patch"):
                st.code(c["suggested_patch"], language="diff")
    for p in res.get("truncated_patches", []):
        st.warning(f"Diff for {p} was cut by the server limit. Lines past the cut were not reviewed.")
    for item in res.get("not_analysed", []):
        st.caption(item)
    md = _markdown(res)
    st.download_button("Export Markdown", md, file_name="code_review.md", mime="text/markdown", key="cr_export")


def _markdown(res: dict) -> str:
    head = f"Verdict: {res.get('verdict', '')}. {res.get('verdict_reason', '')}\n\n"
    rows = [
        {**c, "status": "open", "title": f"{c['title']}", "id": c["path"] + str(c["line"])}
        for c in res.get("comments", [])
    ]
    return head + findings_markdown("Code review", rows, res.get("not_analysed", []))


def render() -> None:
    sess = bootstrap(
        "Code Review",
        subtitle="Review a pull request, a commit or a pasted diff. Comments cite lines the diff adds. Nothing is posted.",
    )
    repo, branch = target_picker(sess, "cr")
    if not repo:
        st.info("Enter a repository above to review its pull requests.")
        return
    tab_pr, tab_commit, tab_diff = st.tabs(["Pull request", "Commit", "Pasted diff"])
    body: dict | None = None
    with tab_pr:
        raw = st.text_input(
            "PR number or URL", key="cr_pr", placeholder="123 or https://github.com/owner/name/pull/123"
        )
        if st.button("Review pull request", type="primary", key="cr_pr_go"):
            num, err = _parse_pr(raw, repo) if raw else (None, "Enter a PR number or URL.")
            if err:
                st.error(err)
            else:
                body = {"kind": "pr", "pr_number": num}
    with tab_commit:
        sha = st.text_input("Commit SHA", key="cr_sha", placeholder="a1b2c3d")
        if st.button("Review commit", key="cr_sha_go"):
            if not sha.strip():
                st.error("Enter a commit SHA.")
            else:
                body = {"kind": "commit", "sha": sha.strip()}
    with tab_diff:
        text = st.text_area("Unified diff", height=260, key="cr_diff", placeholder="--- a/x.py\n+++ b/x.py\n@@ ...")
        if st.button("Review diff", key="cr_diff_go", disabled=not text.strip()):
            body = {"kind": "diff", "diff": text}
    st.caption("Selected-file review is not part of this build. Use a diff, a commit or a PR.")
    if body is not None:
        res = _run_review(sess, repo, body)
        if res is not None:
            st.session_state["cr_result"] = res
    section("Review", "Comments group by category. Each cites a file and a line from the diff.")
    if st.session_state.get("cr_result"):
        _show(st.session_state["cr_result"], repo)
    else:
        st.info("Run a review to see comments and the merge-readiness verdict.")


render()
