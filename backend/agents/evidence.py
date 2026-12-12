"""Turn MCP tool results into numbered, de-duplicated evidence for grounded, citable answers."""

from __future__ import annotations

from typing import Any


def _key(e: dict[str, Any]) -> tuple[Any, ...]:
    return (e["repo"], e["path"], e.get("start_line", 0), e.get("end_line", 0))


def extract_evidence(tool: str, data: Any, repo: str, branch: str) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    out: list[dict[str, Any]] = []

    def add(**kw: Any) -> None:
        e = {
            "repo": repo,
            "branch": branch,
            "symbol": "",
            "chunk_type": "",
            "start_line": 0,
            "end_line": 0,
            "commit_sha": "",
            "score": 0.0,
            "text": "",
            **kw,
        }
        if e["text"] and e["path"]:
            out.append(e)

    if tool in ("search_indexed_repository", "search_documentation"):
        for h in data.get("hits", []):
            add(
                repo=h.get("repo", repo),
                branch=h.get("branch", branch),
                path=h["path"],
                symbol=h.get("symbol", ""),
                chunk_type=h.get("chunk_type", ""),
                start_line=h.get("start_line", 0),
                end_line=h.get("end_line", 0),
                commit_sha=h.get("commit_sha", ""),
                score=h.get("score", 0.0),
                text=h.get("text", ""),
            )
    elif tool == "retrieve_code_context":
        for h in data.get("chunks", []):
            add(
                path=h["path"],
                symbol=h.get("symbol", ""),
                chunk_type=h.get("chunk_type", ""),
                start_line=h.get("start_line", 0),
                end_line=h.get("end_line", 0),
                commit_sha=h.get("commit_sha", ""),
                score=1.0,
                text=h.get("text", ""),
            )
    elif tool == "web_search":
        # Web hits are cited by URL; they carry no repo path, so they never count as repository evidence.
        for h in data.get("results", []):
            add(
                repo="",
                branch="",
                path=h.get("url", ""),
                symbol=h.get("title", ""),
                chunk_type="web",
                text=f"{h.get('title', '')}\n{h.get('snippet', '')}",
                score=1.0,
            )
    elif tool == "read_file":
        add(
            path=data.get("path", ""),
            chunk_type="file",
            start_line=data.get("start_line", 1),
            end_line=data.get("end_line", 0),
            commit_sha=branch,
            score=1.0,
            text=(data.get("content") or "")[:3500],
        )
    elif tool == "analyse_stack_trace":
        for f in data.get("frames", []):
            if f.get("in_repo") and f.get("context"):
                add(
                    path=f["repo_path"],
                    symbol=f.get("symbol", ""),
                    chunk_type="stack_frame",
                    start_line=f["line"],
                    end_line=f["line"],
                    commit_sha=f.get("commit_sha", ""),
                    score=1.0,
                    text=f["context"],
                )
    elif tool == "get_pull_request_details":
        for f in data.get("files", [])[:25]:
            add(
                path=f["path"],
                symbol=f"PR#{data.get('number')}",
                chunk_type="pr_patch",
                commit_sha=data.get("head_sha", ""),
                score=1.0,
                text=(f.get("patch") or "")[:1800],
            )
    elif tool == "get_workflow_run_logs":
        run = data.get("run", {})
        for j in data.get("jobs", []):
            if j.get("log_excerpt"):
                add(
                    path=f"actions/runs/{run.get('id')}/jobs/{j['name']}",
                    symbol=f"{j['name']} ({j.get('conclusion')})",
                    chunk_type="ci_log",
                    commit_sha=run.get("head_sha", ""),
                    score=1.0,
                    text=j["log_excerpt"][:3500],
                )
    return out


def merge_evidence(existing: list[dict[str, Any]], new: list[dict[str, Any]], cap: int = 40) -> list[dict[str, Any]]:
    seen = {_key(e): e for e in existing}
    merged = list(existing)
    for e in new:
        k = _key(e)
        if k in seen:
            if e.get("score", 0) > seen[k].get("score", 0):
                seen[k]["score"] = e["score"]
            continue
        if len(merged) >= cap:
            break
        e = {**e, "n": len(merged) + 1}
        seen[k] = e
        merged.append(e)
    for i, e in enumerate(merged, 1):
        e["n"] = i
    return merged


def citation(e: dict[str, Any]) -> dict[str, Any]:
    return {
        k: e.get(k, "")
        for k in (
            "n",
            "repo",
            "branch",
            "path",
            "symbol",
            "chunk_type",
            "start_line",
            "end_line",
            "commit_sha",
            "score",
        )
    } | {"snippet": e["text"][:600]}
