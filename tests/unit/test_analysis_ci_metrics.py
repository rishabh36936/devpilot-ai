"""CI metric tests on synthetic run records (test data only; the app never invents runs)."""

from __future__ import annotations

from backend.analysis import ci_metrics as m


def _run(rid, conclusion, created, started, updated, sha="a1", name="ci", branch="main", status="completed"):
    return {
        "id": rid,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "head_sha": sha,
        "branch": branch,
        "created_at": created,
        "run_started_at": started,
        "updated_at": updated,
        "url": f"https://github.com/o/r/actions/runs/{rid}",
    }


RUNS = [
    _run(1, "failure", "2026-01-01T10:00:00Z", "2026-01-01T10:01:00Z", "2026-01-01T10:11:00Z", sha="s1"),
    _run(2, "success", "2026-01-01T12:00:00Z", "2026-01-01T12:00:30Z", "2026-01-01T12:05:30Z", sha="s1"),
    _run(3, "success", "2026-01-02T09:00:00Z", "2026-01-02T09:00:10Z", "2026-01-02T09:02:10Z", sha="s2"),
    _run(4, "cancelled", "2026-01-02T10:00:00Z", None, "2026-01-02T10:00:05Z", sha="s3"),
]


def test_success_rate_excludes_cancelled() -> None:
    assert m.success_rate(RUNS) == {"completed": 3, "succeeded": 2, "rate": 66.7}


def test_queue_and_duration_from_timestamps() -> None:
    q = m.queue_stats(RUNS)
    assert q["samples"] == 3
    assert q["median_s"] == 30.0
    assert m.duration_stats(RUNS)["samples"] == 3


def test_flaky_detects_same_commit_both_outcomes() -> None:
    flaky = m.flaky_workflows(RUNS)
    assert flaky == [{"workflow": "ci", "mixed_commits": 1, "commits": 2, "flaky_rate": 50.0}]


def test_mttr_failure_to_next_success() -> None:
    mt = m.mttr(RUNS)
    assert mt["samples"] == 1
    assert mt["median_s"] == 6870.0  # 10:11:00 failure update to 12:05:30 success update


def test_no_deploy_workflow_is_stated_not_invented() -> None:
    d = m.deploy_frequency(RUNS, "main", 7)
    assert d["per_week"] is None
    assert "No deploy" in d["note"]


def test_failure_grouping_uses_job_and_step_without_logs() -> None:
    jobs = {1: [{"name": "test", "conclusion": "failure", "steps": [{"name": "pytest", "conclusion": "failure"}]}]}
    groups = m.group_failures(RUNS, jobs, {})
    assert groups[0]["root_cause_key"] == "ci / test / pytest"
    assert groups[0]["basis"].startswith("failing job and step")


def test_log_signature_from_real_error_line() -> None:
    log = (
        "step\nTraceback (most recent call last):\n  File \"/x/app/a.py\", line 3, in run\n    boom()\nKeyError: 'k'\n"
    )
    sig = m.log_signature(log)
    assert sig.startswith("KeyError|")
    assert m.log_signature("all good") == ""
