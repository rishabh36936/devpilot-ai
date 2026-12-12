"""Analysis routes for the bug-review, code-review and CI pages. Each response reports what could not be analysed."""

from __future__ import annotations

import json
import posixpath
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.analysis import ci_lint, ci_metrics, ci_report
from backend.analysis.investigate import investigate
from backend.analysis.llm_review import review_file
from backend.analysis.review import review_patch
from backend.analysis.scanner import scan_text, should_scan
from backend.api.deps import DB, Developer, Viewer
from backend.api.ops import _ci_repo
from backend.core.config import get_settings
from backend.services.container import get_container
from backend.services.stacktrace import match_frame_to_path, parse_stack_trace

router = APIRouter(prefix="/analysis", tags=["analysis"])

MAX_SCAN_FILES = 300
MAX_TRACE_CHARS = 60_000
WORKFLOW_DIR = ".github/workflows/"


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


class ScanIn(BaseModel):
    ref: str = Field(min_length=1, max_length=200)
    max_files: int = Field(default=150, ge=1, le=MAX_SCAN_FILES)
    llm: bool = False
    llm_max_files: int = Field(default=10, ge=0, le=30)


class TraceIn(BaseModel):
    ref: str = Field(min_length=1, max_length=200)
    trace: str = Field(min_length=1, max_length=MAX_TRACE_CHARS)


class ReviewIn(BaseModel):
    kind: str = Field(pattern="^(pr|commit|diff)$")
    pr_number: int | None = None
    sha: str | None = None
    diff: str | None = Field(default=None, max_length=400_000)


class CiReportIn(BaseModel):
    branch: str = ""
    limit: int = Field(default=60, ge=5, le=100)


async def _file_paths(gh: Any, full_name: str, ref: str) -> tuple[str, list[dict[str, Any]], bool]:
    tree = await gh.get_tree(full_name, ref)
    files = [e for e in tree["entries"] if e["type"] == "file"]
    return tree["commit_sha"], files, bool(tree.get("truncated"))


@router.post("/{owner}/{name}/scan")
async def scan_repo(owner: str, name: str, body: ScanIn, user: Viewer, db: DB) -> StreamingResponse:
    """Stream findings for a repo at a ref, one SSE event per finding as it is found."""
    full_name, _ = await _ci_repo(db, user, owner, name)

    async def gen() -> AsyncIterator[str]:
        gh = get_container().github
        try:
            sha, files, truncated = await _file_paths(gh, full_name, body.ref)
        except Exception as e:  # report the failure; never return a fake result
            yield _sse("error", {"message": f"Could not list the repository tree: {type(e).__name__}"})
            return
        scannable = [f for f in files if should_scan(f["path"], f["size"])]
        todo = scannable[: body.max_files]
        yield _sse(
            "meta",
            {
                "commit_sha": sha,
                "files_listed": len(files),
                "scannable": len(scannable),
                "scanning": len(todo),
                "tree_truncated": truncated,
            },
        )
        counts: dict[str, int] = {}
        skipped: list[str] = []
        files_read = 0
        flagged: list[tuple[str, str]] = []
        for i, f in enumerate(todo, start=1):
            try:
                doc = await gh.read_file(full_name, f["path"], sha)
            except Exception as e:
                skipped.append(f"{f['path']}: read failed ({type(e).__name__})")
                continue
            if doc.get("skipped") or not doc.get("content"):
                skipped.append(f"{f['path']}: {doc.get('skipped') or 'empty'}")
                continue
            text = doc["content"]
            files_read += 1
            hits = scan_text(f["path"], text)
            for h in hits:
                counts[h.severity] = counts.get(h.severity, 0) + 1
                yield _sse("finding", h.to_dict())
            if hits:
                flagged.append((f["path"], text))
            yield _sse("progress", {"done": i, "total": len(todo), "path": f["path"]})
        llm_findings = 0
        if body.llm and body.llm_max_files > 0:
            if not get_settings().openrouter_api_key.get_secret_value():
                yield _sse("llm_unavailable", {"reason": "OPENROUTER_API_KEY is not set on the server."})
            else:
                for path, text in flagged[: body.llm_max_files]:
                    try:
                        for item in await review_file(get_container().llm, path, text, "security and correctness"):
                            llm_findings += 1
                            yield _sse("finding", {"id": f"llm-{llm_findings}", **item})
                    except Exception as e:
                        yield _sse("llm_error", {"path": path, "message": type(e).__name__})
        not_analysed = [
            "Known-vulnerability lookup for dependencies: not performed in this build (no advisory source configured).",
            "Files over the size limit, binary files and vendored directories are not scanned.",
        ]
        if truncated:
            not_analysed.append("GitHub truncated the tree, so some files were not listed.")
        if len(scannable) > len(todo):
            not_analysed.append(f"Only the first {len(todo)} of {len(scannable)} scannable files were scanned.")
        yield _sse(
            "done",
            {
                "counts": counts,
                "llm_findings": llm_findings,
                "files_read": files_read,
                "files_failed": len(skipped),
                "skipped": skipped[:200],
                "not_analysed": not_analysed,
            },
        )

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/{owner}/{name}/investigate")
async def investigate_trace(owner: str, name: str, body: TraceIn, user: Viewer, db: DB) -> dict[str, Any]:
    """Trace a pasted error to repo locations. Only frames that map to indexed files are read."""
    full_name, _ = await _ci_repo(db, user, owner, name)
    gh = get_container().github
    sha, files, _ = await _file_paths(gh, full_name, body.ref)
    paths = [f["path"] for f in files]
    parsed = parse_stack_trace(body.trace)
    wanted: list[str] = []
    for fr in reversed(parsed.frames):
        p = match_frame_to_path(fr, paths)
        if p and p not in wanted and len(wanted) < 8:
            wanted.append(p)
    texts: dict[str, str] = {}
    for p in wanted:
        doc = await gh.read_file(full_name, p, sha)
        if doc.get("content"):
            texts[p] = doc["content"]
    inv = investigate(body.trace, paths, texts.get)
    return {"commit_sha": sha, **inv.to_dict()}


@router.post("/{owner}/{name}/review")
async def review(owner: str, name: str, body: ReviewIn, user: Developer, db: DB) -> dict[str, Any]:
    """Review a pull request, a commit or a pasted unified diff. Comments cite added lines of that diff."""
    full_name, _ = await _ci_repo(db, user, owner, name)
    gh = get_container().github
    truncated: list[str] = []
    if body.kind == "pr":
        if body.pr_number is None:
            return {"error": "pr_number is required for kind=pr"}
        pr = await gh.get_pull_request(full_name, body.pr_number)
        parts = []
        for f in pr["files"]:
            if not f["patch"]:
                continue
            parts.append(f"--- a/{f['path']}\n+++ b/{f['path']}\n{f['patch']}")
            if len(f["patch"]) >= 6000:
                truncated.append(f["path"])
        title = {"number": pr["number"], "title": pr["title"], "base": pr["base_ref"], "head_sha": pr["head_sha"]}
        diff = "\n".join(parts)
    elif body.kind == "commit":
        if not body.sha:
            return {"error": "sha is required for kind=commit"}
        c = await gh.get_commit(full_name, body.sha)
        parts = [f"--- a/{f['path']}\n+++ b/{f['path']}\n{f['patch']}" for f in c["files"] if f["patch"]]
        truncated = [f["path"] for f in c["files"] if len(f["patch"]) >= 4000]
        title = {"sha": c["sha"], "title": c["message"].splitlines()[0] if c["message"] else ""}
        diff = "\n".join(parts)
    else:
        title = {"title": "Pasted diff"}
        diff = body.diff or ""
    if diff:
        rv = review_patch(diff)
        result: dict[str, Any] = {**rv.__dict__, "comments": [c.to_dict() for c in rv.comments]}
    else:
        result = {
            "comments": [],
            "files": [],
            "verdict": "no diff",
            "verdict_reason": "The diff is empty.",
            "summary": {},
        }
    return {
        **title,
        **result,
        "truncated_patches": truncated,
        "not_analysed": ["Patches longer than the server limit are cut, so lines past the cut are not reviewed."]
        if truncated
        else [],
    }


@router.post("/{owner}/{name}/ci-report")
async def ci_report_route(owner: str, name: str, body: CiReportIn, user: Viewer, db: DB) -> dict[str, Any]:
    """CI metrics from real Actions data, plus a lint of the workflow files. A repo with no workflows says so."""
    full_name, _ = await _ci_repo(db, user, owner, name)
    gh = get_container().github
    meta = await gh.get_repository(full_name)
    default_branch = meta.get("default_branch", "main")
    tree = await gh.get_tree(full_name, default_branch)
    wf_paths = [
        e["path"]
        for e in tree["entries"]
        if e["type"] == "file"
        and e["path"].startswith(WORKFLOW_DIR)
        and posixpath.splitext(e["path"])[1] in (".yml", ".yaml")
    ]
    if not wf_paths:
        return {
            "has_ci": False,
            "message": f"No GitHub Actions workflows found under {WORKFLOW_DIR} on {default_branch}.",
        }
    lint = []
    for p in wf_paths[:30]:
        doc = await gh.read_file(full_name, p, default_branch)
        if doc.get("content"):
            lint.extend(ci_lint.lint_workflow(p, doc["content"]))
    runs = await gh.get_workflow_runs(full_name, branch=body.branch, max_items=body.limit)
    if not runs:
        return {
            "has_ci": True,
            "message": "Workflows exist but no runs were returned for this filter.",
            "workflows": wf_paths,
            "lint": [f.to_dict() for f in lint],
            "metrics": None,
            "recommendations": [],
        }
    jobs_by_run: dict[int, list[dict[str, Any]]] = {}
    for r in runs[:20]:
        jobs_by_run[r["id"]] = await gh.get_run_jobs(full_name, r["id"])
    logs: dict[int, str] = {}
    for r in runs:
        if r.get("conclusion") not in ("failure", "timed_out"):
            continue
        if len(logs) >= 5:
            break
        failing = [j for j in jobs_by_run.get(r["id"], []) if j.get("conclusion") == "failure"]
        if failing:
            logs[r["id"]] = await gh.get_job_logs(full_name, failing[0]["id"], max_bytes=60_000)
    window_days = 1.0
    stamps = [ci_metrics._ts(r.get("created_at")) for r in runs]
    valid = [s for s in stamps if s is not None]
    if len(valid) >= 2:
        window_days = max(1.0, (max(valid) - min(valid)).total_seconds() / 86400)
    metrics = ci_report.build_metrics(runs, jobs_by_run, logs, default_branch, window_days)
    return {
        "has_ci": True,
        "workflows": wf_paths,
        "default_branch": default_branch,
        "runs_analysed": len(runs),
        "jobs_analysed_for_runs": len(jobs_by_run),
        "logs_analysed": len(logs),
        "metrics": metrics,
        "lint": [f.to_dict() for f in lint],
        "recommendations": ci_report.recommendations(metrics, lint),
        "not_analysed": ["Lead time uses run creation time, not commit time (commit dates are not fetched)."],
    }
