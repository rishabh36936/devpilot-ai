from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from frontend.components.analysis_common import (
    STATUS_LABELS,
    STATUSES,
    filter_findings,
    findings_markdown,
    split_repo,
    target_picker,
)
from frontend.components.layout import bootstrap
from frontend.services.api_client import ApiError
from frontend.styles.theme import section

SEVERITIES = ["critical", "high", "medium", "low", "info"]
CATEGORIES = ["security", "correctness", "performance", "readability", "tests"]
SOURCES = ["static", "secret", "llm"]


def _run_scan(sess, repo: str, branch: str, max_files: int, use_llm: bool, llm_max: int) -> None:
    owner, name = split_repo(repo)
    st.session_state["bug_findings"] = []
    st.session_state["bug_done"] = None
    st.session_state["bug_status"] = {}
    status = st.status("Scanning repository", expanded=True)
    progress = st.progress(0.0, text="Listing files")
    body = {"ref": branch, "max_files": max_files, "llm": use_llm, "llm_max_files": llm_max}
    try:
        for item in sess.api.stream(f"/analysis/{owner}/{name}/scan", body, timeout=900.0):
            if item.event == "finding":
                st.session_state["bug_findings"].append(item.data)
            elif item.event == "meta":
                status.write(
                    f"Commit {str(item.data.get('commit_sha', ''))[:10]}: scanning {item.data.get('scanning')} of "
                    f"{item.data.get('scannable')} scannable files ({item.data.get('files_listed')} listed)."
                )
            elif item.event == "progress":
                done, total = item.data.get("done", 0), max(1, item.data.get("total", 1))
                progress.progress(min(1.0, done / total), text=f"{done}/{total} {item.data.get('path', '')}")
            elif item.event == "llm_unavailable":
                status.write(f"LLM review not run: {item.data.get('reason', '')}")
            elif item.event == "llm_error":
                status.write(f"LLM review failed for {item.data.get('path', '')}: {item.data.get('message', '')}")
            elif item.event == "error":
                st.error(item.data.get("message", "Scan failed."))
            elif item.event == "done":
                st.session_state["bug_done"] = item.data
    except ApiError as e:
        st.error(e.user_message())
    status.update(label="Scan finished", state="complete")


def _findings_view() -> None:
    findings = st.session_state.get("bug_findings", [])
    statuses = st.session_state.get("bug_status", {})
    done = st.session_state.get("bug_done")
    if not findings and not done:
        st.info("No scan yet. Choose a branch and run a scan. Findings appear as they are found.")
        return
    counts = {s: sum(1 for f in findings if f.get("severity") == s) for s in SEVERITIES}
    st.caption("  |  ".join(f"{k}: {v}" for k, v in counts.items()) + f"  |  total: {len(findings)}")
    c1, c2, c3, c4 = st.columns(4)
    sev = c1.multiselect("Severity", SEVERITIES, default=SEVERITIES, key="bug_f_sev")
    cat = c2.multiselect("Category", CATEGORIES, default=CATEGORIES, key="bug_f_cat")
    src = c3.multiselect("Source", SOURCES, default=SOURCES, key="bug_f_src")
    sort_by = c4.selectbox("Sort by", ["severity", "confidence", "location"], key="bug_f_sort")
    c5, c6 = st.columns(2)
    min_conf = c5.slider("Minimum confidence", 0.0, 1.0, 0.0, 0.05, key="bug_f_conf")
    shown = c6.multiselect(
        "Status", list(STATUSES), default=["open"], format_func=lambda s: STATUS_LABELS[s], key="bug_f_status"
    )
    rows = filter_findings(
        findings,
        severities=set(sev),
        categories=set(cat),
        sources=set(src),
        min_confidence=min_conf,
        statuses=set(shown),
        statuses_by_id=statuses,
        sort_by=sort_by,
    )
    if rows:
        frame = pd.DataFrame(
            [
                {
                    "severity": r["severity"],
                    "category": r["category"],
                    "title": r["title"],
                    "file": r["path"],
                    "line": r["line"],
                    "confidence": r["confidence"],
                    "source": r["source"],
                    "status": r["status"],
                    "id": r["id"],
                }
                for r in rows
            ]
        )
        st.dataframe(frame, hide_index=True, width="stretch")
        by_id = {r["id"]: r for r in rows}
        pick = st.selectbox(
            "Finding",
            list(by_id),
            format_func=lambda i: f"{by_id[i]['severity']}  {by_id[i]['path']}:{by_id[i]['line']}  {by_id[i]['title']}",
            key="bug_pick",
        )
        f = by_id[pick]
        st.markdown(f"**{f['title']}**  ")
        st.write(f["explanation"])
        st.caption(f"Confidence {f['confidence']} | Source {f['source']} | {f['path']}:{f['line']}")
        st.code(f.get("snippet", ""), language="text")
        if f.get("fix_diff"):
            st.code(f["fix_diff"], language="diff")
        b1, b2, b3 = st.columns(3)
        if b1.button("Mark false positive", key="bug_fp"):
            st.session_state["bug_status"][pick] = "false_positive"
            st.rerun()
        if b2.button("Mark resolved", key="bug_res"):
            st.session_state["bug_status"][pick] = "resolved"
            st.rerun()
        if b3.button("Reopen", key="bug_reopen"):
            st.session_state["bug_status"][pick] = "open"
            st.rerun()
    else:
        st.caption("No findings match these filters.")
    if done:
        if done.get("files_read", 0) == 0:
            st.error("No files could be read, so this scan produced no result. See the skipped list below.")
        elif done.get("files_failed", 0):
            st.warning(f"{done['files_failed']} file(s) could not be read, so this result is incomplete.")
    not_analysed = (done or {}).get("not_analysed", [])
    if done:
        st.caption(f"LLM findings: {done.get('llm_findings', 0)}")
        with st.expander("Not analysed in this scan"):
            for item in not_analysed:
                st.write(f"- {item}")
            skipped = done.get("skipped", [])
            if skipped:
                st.write("Skipped files:")
                st.code("\n".join(skipped[:100]), language="text")
    export_rows = [{**f, "status": statuses.get(str(f.get("id")), "open")} for f in findings]
    c1, c2 = st.columns(2)
    c1.download_button(
        "Export JSON",
        json.dumps({"findings": export_rows, "not_analysed": not_analysed}, indent=2),
        file_name="bug_findings.json",
        mime="application/json",
        key="bug_exp_json",
    )
    c2.download_button(
        "Export Markdown",
        findings_markdown("Bug investigation findings", export_rows, not_analysed),
        file_name="bug_findings.md",
        mime="text/markdown",
        key="bug_exp_md",
    )


def _investigate_view(sess, repo: str, branch: str) -> None:
    owner, name = split_repo(repo)
    trace = st.text_area(
        "Paste an error or stack trace",
        height=220,
        key="bug_trace",
        placeholder="Traceback (most recent call last): ...",
    )
    if not st.button("Trace to repository", type="primary", disabled=not trace.strip(), key="bug_trace_go"):
        return
    try:
        res = sess.api.request(
            "POST", f"/analysis/{owner}/{name}/investigate", json_body={"ref": branch, "trace": trace}, timeout=120
        )
    except ApiError as e:
        st.error(e.user_message())
        return
    st.write(f"Exception: `{res.get('exception') or 'not found'}`  Message: {res.get('message') or ''}")
    st.caption(
        f"Frames: {res.get('frames_total')} total, {res.get('frames_in_repo')} map to repository files. {res.get('note', '')}"
    )
    if res.get("unmapped_files"):
        st.caption("Not in repository: " + ", ".join(res["unmapped_files"][:10]))
    if not res.get("candidates"):
        st.info(res.get("note", "No candidate locations."))
    for c in res.get("candidates", []):
        with st.expander(f"{c['path']}:{c['line']} in {c['function']}  (confidence {c['confidence']})", expanded=True):
            st.write(c["explanation"])
            st.code(c["snippet"], language="text")
            for hit in c.get("rule_hits", []):
                st.caption(f"Rule also matches this line: {hit}")


def render() -> None:
    sess = bootstrap(
        "Bug Investigation",
        subtitle="Scan a repository for security and correctness issues, or trace an error to likely locations. Nothing is modified.",
    )
    repo, branch = target_picker(sess, "bug")
    if not repo or not branch:
        st.info("Connect and index a repository first, or enter owner/name above.")
        return
    tab_scan, tab_trace = st.tabs(["Scan repository", "Trace an error"])
    with tab_scan:
        c1, c2, c3 = st.columns(3)
        max_files = c1.number_input("Files to scan", min_value=1, max_value=300, value=150, key="bug_max_files")
        use_llm = c2.checkbox("Also run LLM review on flagged files", value=False, key="bug_use_llm")
        llm_max = c3.number_input("Files for LLM review", min_value=0, max_value=30, value=10, key="bug_llm_max")
        if st.button("Run scan", type="primary", key="bug_scan_go"):
            _run_scan(sess, repo, branch, int(max_files), bool(use_llm), int(llm_max))
        section(
            "Findings",
            "Each finding names a real file and line. Confidence comes from the rule, or is capped for LLM output.",
        )
        _findings_view()
    with tab_trace:
        _investigate_view(sess, repo, branch)


render()
