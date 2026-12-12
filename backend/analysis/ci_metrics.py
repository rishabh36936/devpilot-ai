"""CI metrics computed from GitHub Actions run and job records. Pure functions. None means not measurable."""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from backend.services.stacktrace import normalise_signature, parse_stack_trace

SUCCESS = {"success"}
FAILURE = {"failure", "timed_out", "startup_failure", "action_required"}
DEPLOY_NAME = re.compile(r"deploy|release|publish", re.I)
_ERR_LINE = re.compile(r"(Error|Exception|FAILED|fatal:|ERROR)")


def _ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def _secs(a: str | None, b: str | None) -> float | None:
    da, db = _ts(a), _ts(b)
    if da is None or db is None:
        return None
    return max(0.0, (db - da).total_seconds())


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, round(q * (len(s) - 1))))
    return round(s[idx], 1)


def _r(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def completed(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs that finished with a conclusion that says something about health (cancelled and skipped do not)."""
    return [
        r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in (None, "cancelled", "skipped")
    ]


def success_rate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    done = completed(runs)
    ok = sum(1 for r in done if r.get("conclusion") in SUCCESS)
    return {"completed": len(done), "succeeded": ok, "rate": _r(100.0 * ok / len(done)) if done else None}


def durations(runs: list[dict[str, Any]]) -> list[float]:
    """Run duration from start to last update. updated_at is the last change, so this is an approximation."""
    return [
        d
        for r in completed(runs)
        if (d := _secs(r.get("run_started_at") or r.get("created_at"), r.get("updated_at"))) is not None
    ]


def duration_stats(runs: list[dict[str, Any]]) -> dict[str, Any]:
    vals = durations(runs)
    return {
        "samples": len(vals),
        "median_s": _r(statistics.median(vals)) if vals else None,
        "p90_s": _pct(vals, 0.9),
        "note": "Duration is run start to last update, an approximation.",
    }


def queue_stats(runs: list[dict[str, Any]]) -> dict[str, Any]:
    vals = [q for r in runs if (q := _secs(r.get("created_at"), r.get("run_started_at"))) is not None]
    return {"samples": len(vals), "median_s": _r(statistics.median(vals)) if vals else None, "p90_s": _pct(vals, 0.9)}


def duration_trend(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Median duration and success count per day, ordered by date."""
    by_day: dict[str, list[float]] = defaultdict(list)
    ok_by_day: Counter[str] = Counter()
    for r in completed(runs):
        day = (r.get("created_at") or "")[:10]
        if not day:
            continue
        if (d := _secs(r.get("run_started_at") or r.get("created_at"), r.get("updated_at"))) is not None:
            by_day[day].append(d)
        if r.get("conclusion") in SUCCESS:
            ok_by_day[day] += 1
    return [
        {"day": day, "median_s": _r(statistics.median(v)), "runs": len(v), "succeeded": ok_by_day[day]}
        for day, v in sorted(by_day.items())
    ]


def flaky_workflows(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Workflows where the same commit both failed and passed. A signal of flakiness, not proof."""
    by_sha: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in completed(runs):
        sha, name = r.get("head_sha") or "", r.get("name") or "(unnamed)"
        if not sha:
            continue
        outcome = "ok" if r.get("conclusion") in SUCCESS else "fail" if r.get("conclusion") in FAILURE else ""
        if outcome:
            by_sha[(name, sha)].add(outcome)
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # name -> [mixed commits, commits]
    for (name, _sha), outcomes in by_sha.items():
        per[name][1] += 1
        if outcomes == {"ok", "fail"}:
            per[name][0] += 1
    return sorted(
        (
            {"workflow": n, "mixed_commits": m, "commits": t, "flaky_rate": _r(100.0 * m / t) if t else None}
            for n, (m, t) in per.items()
            if m > 0
        ),
        key=lambda x: (-x["mixed_commits"], x["workflow"]),
    )


def slowest_jobs(jobs: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    by_name: dict[str, list[float]] = defaultdict(list)
    for j in jobs:
        if (d := _secs(j.get("started_at"), j.get("completed_at"))) is not None:
            by_name[j.get("name") or "(unnamed)"].append(d)
    rows = [
        {"job": n, "runs": len(v), "median_s": _r(statistics.median(v)), "max_s": _r(max(v))}
        for n, v in by_name.items()
    ]
    return sorted(rows, key=lambda x: -float(x["median_s"] or 0))[:limit]


def deploy_frequency(runs: list[dict[str, Any]], default_branch: str, window_days: float) -> dict[str, Any]:
    """Successful deploy-like runs on the default branch per week. None when no deploy-like workflow exists."""
    deploys = [
        r
        for r in completed(runs)
        if DEPLOY_NAME.search(r.get("name") or "")
        and r.get("branch") == default_branch
        and r.get("conclusion") in SUCCESS
    ]
    if not any(DEPLOY_NAME.search(r.get("name") or "") for r in runs):
        return {"per_week": None, "deploys": 0, "note": "No deploy, release or publish workflow found in the window."}
    weeks = max(window_days / 7.0, 1 / 7)
    return {
        "per_week": _r(len(deploys) / weeks),
        "deploys": len(deploys),
        "note": f"Successful deploy-like runs on {default_branch} (workflow name match).",
    }


def lead_time_proxy(runs: list[dict[str, Any]], default_branch: str) -> dict[str, Any]:
    """Proxy only: from a deploy-like run's creation to its completion. Commit time is not fetched, so this is not true lead time."""
    vals = [
        d
        for r in completed(runs)
        if DEPLOY_NAME.search(r.get("name") or "")
        and r.get("branch") == default_branch
        and r.get("conclusion") in SUCCESS
        if (d := _secs(r.get("created_at"), r.get("updated_at"))) is not None
    ]
    return {
        "samples": len(vals),
        "median_s": _r(statistics.median(vals)) if vals else None,
        "note": "Proxy: run creation to completion. Not commit-to-production lead time.",
    }


def mttr(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Per workflow and branch: time from a failure to the next success of the same workflow."""
    seq: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in completed(runs):
        seq[(r.get("name") or "", r.get("branch") or "")].append(r)
    gaps: list[float] = []
    for rs in seq.values():
        rs.sort(key=lambda x: x.get("created_at") or "")
        open_fail: dict[str, Any] | None = None
        for r in rs:
            if r.get("conclusion") in FAILURE and open_fail is None:
                open_fail = r
            elif r.get("conclusion") in SUCCESS and open_fail is not None:
                if (g := _secs(open_fail.get("updated_at"), r.get("updated_at"))) is not None:
                    gaps.append(g)
                open_fail = None
    return {
        "samples": len(gaps),
        "median_s": _r(statistics.median(gaps)) if gaps else None,
        "note": "Failure-to-next-success on the same workflow and branch. Unrecovered failures are not counted.",
    }


def log_signature(log: str) -> str:
    """Stable signature for a failed job's log: exception + normalised message + top frame. Empty if no error line."""
    lines = [ln for ln in log.splitlines() if _ERR_LINE.search(ln)][-40:]
    if not lines:
        return ""
    parsed = parse_stack_trace("\n".join(lines))
    if not parsed.exception:
        return ""
    return normalise_signature(parsed.exception, parsed.message, parsed.frames)


def group_failures(
    runs: list[dict[str, Any]],
    jobs_by_run: dict[int, list[dict[str, Any]]],
    logs_by_run: dict[int, str],
) -> list[dict[str, Any]]:
    """Group failed runs by root-cause signature when logs were analysed, otherwise by failing job and step."""
    groups: dict[str, dict[str, Any]] = {}
    for r in runs:
        if r.get("conclusion") not in FAILURE:
            continue
        rid = int(r.get("id") or 0)
        failing = [j for j in jobs_by_run.get(rid, []) if j.get("conclusion") in FAILURE]
        step = ""
        job = ""
        for j in failing:
            job = j.get("name") or ""
            for s in j.get("steps") or []:
                if s.get("conclusion") in FAILURE:
                    step = s.get("name") or ""
                    break
            break
        sig = log_signature(logs_by_run[rid]) if rid in logs_by_run else ""
        if sig:
            key, basis = sig, "log signature"
        elif job:
            key, basis = f"{r.get('name')} / {job} / {step or '?'}", "failing job and step (no log analysed)"
        else:
            key, basis = f"{r.get('name')} / no job data", "run conclusion only"
        g = groups.setdefault(
            key, {"root_cause_key": key, "basis": basis, "count": 0, "example_run_ids": [], "example_urls": []}
        )
        g["count"] += 1
        if len(g["example_run_ids"]) < 5:
            g["example_run_ids"].append(rid)
            g["example_urls"].append(r.get("url", ""))
    return sorted(groups.values(), key=lambda g: -g["count"])[:15]
