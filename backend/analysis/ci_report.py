"""Assemble the CI report: metrics from run data, lint from workflow files, and prioritised recommendations.

Every recommendation cites the number or finding it was derived from. No recommendation is emitted without data.
"""

from __future__ import annotations

from typing import Any

from backend.analysis import ci_metrics as m
from backend.analysis.ci_lint import LintFinding

_SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def build_metrics(
    runs: list[dict[str, Any]],
    jobs_by_run: dict[int, list[dict[str, Any]]],
    logs_by_run: dict[int, str],
    default_branch: str,
    window_days: float,
) -> dict[str, Any]:
    all_jobs = [j for js in jobs_by_run.values() for j in js]
    return {
        "runs_total": len(runs),
        "success": m.success_rate(runs),
        "duration": m.duration_stats(runs),
        "queue": m.queue_stats(runs),
        "duration_trend": m.duration_trend(runs),
        "flaky": m.flaky_workflows(runs),
        "slowest_jobs": m.slowest_jobs(all_jobs),
        "deploy_frequency": m.deploy_frequency(runs, default_branch, window_days),
        "lead_time": m.lead_time_proxy(runs, default_branch),
        "mttr": m.mttr(runs),
        "failure_groups": m.group_failures(runs, jobs_by_run, logs_by_run),
        "logs_analysed": len(logs_by_run),
    }


def recommendations(metrics: dict[str, Any], lint: list[LintFinding]) -> list[dict[str, Any]]:
    """Prioritised actions. Each item lists the evidence it came from."""
    recs: list[dict[str, Any]] = []
    rate = metrics["success"]["rate"]
    if rate is not None and rate < 90:
        recs.append(
            {
                "priority": "high",
                "action": "Fix the most frequent failure group first.",
                "evidence": f"Success rate {rate}% over {metrics['success']['completed']} completed runs.",
            }
        )
    for fl in metrics["flaky"][:3]:
        recs.append(
            {
                "priority": "high",
                "action": f"Investigate flakiness in '{fl['workflow']}'.",
                "evidence": f"{fl['mixed_commits']} commit(s) both failed and passed in this workflow.",
            }
        )
    med = metrics["duration"]["median_s"]
    if med and med > 900:
        recs.append(
            {
                "priority": "medium",
                "action": "Shorten the pipeline: split or cache slow steps.",
                "evidence": f"Median run duration {round(med / 60, 1)} min.",
            }
        )
    q = metrics["queue"]["median_s"]
    if q and q > 120:
        recs.append(
            {
                "priority": "medium",
                "action": "Reduce queue time: check runner capacity or concurrency limits.",
                "evidence": f"Median queue time {round(q)} s.",
            }
        )
    for lf in sorted(lint, key=lambda f: (_SEV_RANK.get(f.severity, 9), -f.confidence))[:8]:
        recs.append(
            {"priority": lf.severity, "action": f"{lf.title} ({lf.path}:{lf.line})", "evidence": lf.explanation}
        )
    recs.sort(key=lambda r: _SEV_RANK.get(r["priority"], 9))
    return recs
