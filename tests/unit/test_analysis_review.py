"""Tests for diff review and workflow lint against planted fixtures."""

from __future__ import annotations

from pathlib import Path

from backend.analysis.ci_lint import lint_workflow
from backend.analysis.review import parse_unified_diff, review_patch

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "analysis_repo"


def test_diff_comments_cite_added_lines_only() -> None:
    patch = (FIX / "planted.diff").read_text()
    added = parse_unified_diff(patch)
    assert added["app/settings.py"][2] == (4, 'cfg = yaml.load(open("cfg.yml"))')
    res = review_patch(patch)
    assert res.comments, "planted issues must produce comments"
    added_set = {(p, ln) for p, lines in added.items() for ln, _ in lines}
    for c in res.comments:
        if c.line:
            assert (c.path, c.line) in added_set
    by_title = {c.title: c for c in res.comments}
    assert by_title["yaml.load without SafeLoader"].line == 4
    assert by_title["No test changed in this diff"].line == 2
    assert res.verdict == "not ready"


def test_removed_lines_are_not_commented() -> None:
    patch = "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-cfg = yaml.load(f)\n+cfg = 1\n"
    res = review_patch(patch)
    assert [c for c in res.comments if c.category == "security"] == []


def test_workflow_lint_planted_issues_at_real_lines() -> None:
    text = (FIX / ".github" / "workflows" / "ci.yml").read_text()
    found = {f.rule: f.line for f in lint_workflow(".github/workflows/ci.yml", text)}
    assert found["WF-PRT-CHECKOUT"] == 2
    assert found["WF-ACTION-BRANCH"] == 10
    assert found["WF-ACTION-OLD"] == 7
    assert found["WF-SECRET-ECHO"] == 12
    assert found["WF-CURL-PIPE"] == 13
    assert found["WF-PERMISSIONS"] == 1
    assert found["WF-NO-TIMEOUT"] == 4


def test_unparsable_workflow_is_reported_not_skipped() -> None:
    out = lint_workflow("bad.yml", "jobs:\n  a: [unclosed\n")
    assert [f.rule for f in out] == ["WF-PARSE"]


def test_sha_pinned_action_version_comes_from_comment_not_hex() -> None:
    sha = "3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c"
    old = f"name: x\non: push\npermissions: {{}}\njobs:\n  a:\n    timeout-minutes: 5\n    runs-on: x\n    steps:\n      - uses: actions/download-artifact@{sha} # v3.0.0\n"
    new = old.replace("# v3.0.0", "# v8.0.1")
    assert any(f.rule == "WF-ACTION-OLD" for f in lint_workflow("w.yml", old))
    assert not any(f.rule == "WF-ACTION-OLD" for f in lint_workflow("w.yml", new))


def test_repeated_action_ref_is_cited_at_each_jobs_own_line() -> None:
    text = (
        "name: x\non: push\npermissions: {}\njobs:\n"
        "  a:\n    timeout-minutes: 5\n    runs-on: x\n    steps:\n      - uses: actions/checkout@v2\n"
        "  b:\n    timeout-minutes: 5\n    runs-on: x\n    steps:\n      - uses: actions/checkout@v2\n"
    )
    lines = sorted(f.line for f in lint_workflow("w.yml", text) if f.rule == "WF-ACTION-OLD")
    assert lines == [9, 14]
