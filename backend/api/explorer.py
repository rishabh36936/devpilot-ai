"""Repository explorer routes: overview, whole-repo code graph, hotspots, contributors, signals, impact.

Derived from the index (paths, symbols, imports, blob SHAs) plus bounded GitHub reads. Blob content is read only for
code files, capped per request. Only extracted facts are cached, keyed by blob SHA. Anything not computed is returned
with status 'not_implemented' or 'unavailable' and a reason.
"""

from __future__ import annotations

import asyncio
import json
import tomllib
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from backend.api.deps import DB, Viewer
from backend.core.safety import validate_ref
from backend.core.secrets_scan import redact
from backend.models.tables import IndexedFile
from backend.services import repos as repo_svc
from backend.services.codeanalysis import build_repo_graph, dead_code_candidates, impact_of, import_cycles
from backend.services.codeintel import CODE_LANGS, FileFacts, extract
from backend.services.container import get_container
from backend.services.explorer_metrics import ENTRY_NAMES, hotspots, is_test_path, language_breakdown, security_hits

router = APIRouter(prefix="/repos/{owner}/{name}/explorer", tags=["explorer"])
_FACTS_CACHE: OrderedDict[str, FileFacts] = OrderedDict()
_FACTS_CACHE_MAX = 5000
MAX_GRAPH_FILES = 1000
MANIFESTS = ("pyproject.toml", "requirements.txt", "package.json")
COVERAGE_REPORTS = ("coverage.xml", "lcov.info", "coverage/lcov.info", ".coverage")


async def _rows(db: DB, repo_id: str, branch: str) -> list[IndexedFile]:
    stmt = select(IndexedFile).where(IndexedFile.repo_id == repo_id, IndexedFile.branch == branch)
    return list((await db.execute(stmt)).scalars())


async def _facts_for(full_name: str, row: IndexedFile) -> FileFacts | None:
    """Facts for one indexed code file. Cached by blob SHA; None when the blob cannot be read (too large, binary)."""
    hit = _FACTS_CACHE.get(row.blob_sha)
    if hit is not None:
        _FACTS_CACHE.move_to_end(row.blob_sha)
        return hit
    text = await get_container().github.read_blob(full_name, row.blob_sha)
    if text is None:
        return None
    facts = extract(row.path, row.language, text)
    _FACTS_CACHE[row.blob_sha] = facts
    if len(_FACTS_CACHE) > _FACTS_CACHE_MAX:
        _FACTS_CACHE.popitem(last=False)
    return facts


async def _graph_facts(
    full_name: str, rows: list[IndexedFile], max_files: int
) -> tuple[list[FileFacts], dict[str, str]]:
    """Facts for the code files (bounded). Returns (facts, skipped reasons keyed by path)."""
    code = sorted((r for r in rows if r.language in CODE_LANGS), key=lambda r: r.path)[:max_files]
    sem = asyncio.Semaphore(8)

    async def one(r: IndexedFile) -> tuple[IndexedFile, FileFacts | None]:
        async with sem:
            try:
                return r, await _facts_for(full_name, r)
            except Exception:  # one unreadable blob must not fail the graph
                return r, None

    got = await asyncio.gather(*(one(r) for r in code))
    facts: list[FileFacts] = []
    skipped: dict[str, str] = {}
    for r, f in got:
        if f is None:
            skipped[r.path] = "blob could not be read (too large, binary, or unavailable from GitHub)"
        else:
            facts.append(f)
    return facts, skipped


def _declared_deps(path: str, text: str) -> list[str]:
    """Dependency names declared in a manifest (names only, no versions looked up)."""
    try:
        if path.endswith("pyproject.toml"):
            data = tomllib.loads(text)
            return sorted(_dep_name(d) for d in data.get("project", {}).get("dependencies", []))
        if path.endswith("requirements.txt"):
            return sorted(_dep_name(ln) for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
        if path.endswith("package.json"):
            data = json.loads(text)
            names = list(data.get("dependencies", {})) + list(data.get("devDependencies", {}))
            return sorted(names)
    except (ValueError, tomllib.TOMLDecodeError, AttributeError, TypeError):
        return []
    return []


def _dep_name(spec: str) -> str:
    for sep in ("==", ">=", "<=", "~=", "!=", ">", "<", "[", ";", " ", "@"):
        spec = spec.split(sep, 1)[0]
    return spec.strip()


@router.get("/overview")
async def overview(owner: str, name: str, user: Viewer, db: DB, branch: str = "") -> dict[str, Any]:
    """Languages, entry points, stack, test and security signals, plus the not-yet-built sections as explicit states."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    br = branch or repo.default_branch
    validate_ref(br)
    rows = await _rows(db, repo.id, br)
    paths = [r.path for r in rows]
    entry = sorted(p for p in paths if p.rsplit("/", 1)[-1] in ENTRY_NAMES)
    tests = [p for p in paths if is_test_path(p)]
    security = [{"path": p, "reasons": security_hits(p)} for p in paths if security_hits(p)]
    manifests = [p for p in paths if p.rsplit("/", 1)[-1] in MANIFESTS]
    stack: dict[str, list[str]] = {}
    for p in manifests:
        if p.endswith(".txt") or p.endswith(".toml") or p.endswith(".json"):
            row = next(r for r in rows if r.path == p)
            text = await get_container().github.read_blob(repo.full_name, row.blob_sha)
            stack[p] = _declared_deps(p, text) if text else []
    coverage = [p for p in paths if p in COVERAGE_REPORTS]
    return {
        "repo": repo.full_name,
        "branch": br,
        "indexed_files": len(rows),
        "languages": language_breakdown([{"language": r.language, "size": r.size} for r in rows]),
        "entry_points": entry,
        "declared_dependencies": stack,
        "tests": {"test_files": len(tests), "source_files": len(rows) - len(tests)},
        "security_sensitive": security,
        "coverage": {
            "status": "reported" if coverage else "unavailable",
            "reports": coverage,
            "percent": None,
            "reason": "coverage values are not parsed yet" if coverage else "no coverage report in the index",
        },
        "dependency_health": {
            "status": "not_implemented",
            "reason": "outdated and vulnerability lookups are not implemented yet",
        },
        "signals": {"status": "see_signals_route", "reason": "open issues and PRs are served by the /signals route"},
    }


@router.get("/graph")
async def code_graph(
    owner: str,
    name: str,
    user: Viewer,
    db: DB,
    branch: str = "",
    max_files: int = Query(300, ge=10, le=MAX_GRAPH_FILES),
) -> dict[str, Any]:
    """Whole-repo symbol graph for the indexed code files (bounded blob reads, cached facts)."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    br = branch or repo.default_branch
    validate_ref(br)
    rows = await _rows(db, repo.id, br)
    code_total = sum(1 for r in rows if r.language in CODE_LANGS)
    facts, skipped = await _graph_facts(repo.full_name, rows, max_files)
    g = build_repo_graph(facts)
    edges = g["edges"]
    symbol_nodes = {k: v for k, v in g["nodes"].items()}
    return {
        "repo": repo.full_name,
        "branch": br,
        "nodes": list(symbol_nodes.values()),
        "edges": edges,
        "cycles": import_cycles(edges),
        "dead_code_candidates": dead_code_candidates(g["nodes"], edges),
        "stats": {
            "code_files_indexed": code_total,
            "code_files_analysed": len(facts),
            "truncated": code_total > len(facts) + len(skipped),
            "max_files": max_files,
        },
        "skipped": [{"path": p, "reason": why} for p, why in sorted(skipped.items())],
    }


@router.get("/hotspots")
async def churn_hotspots(
    owner: str, name: str, user: Viewer, db: DB, branch: str = "", sample: int = Query(30, ge=1, le=50)
) -> dict[str, Any]:
    """Churn and ownership over the last `sample` commits on the branch (one GitHub call per commit)."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    br = branch or repo.default_branch
    validate_ref(br)
    gh = get_container().github
    commits = await gh.get_commits(repo.full_name, ref=br, max_items=sample)
    sem = asyncio.Semaphore(8)

    async def detail(sha: str) -> dict[str, Any]:
        async with sem:
            return await gh.get_commit(repo.full_name, sha)

    details = await asyncio.gather(*(detail(c["sha"]) for c in commits)) if commits else []
    return {
        "repo": repo.full_name,
        "branch": br,
        "sampled_commits": len(details),
        "note": "Counts cover only the sampled commits, not the full history.",
        "hotspots": hotspots(details),
    }


@router.get("/contributors")
async def contributors(owner: str, name: str, user: Viewer, db: DB) -> dict[str, Any]:
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    rows = await get_container().github.get_contributors(repo.full_name)
    return {"repo": repo.full_name, "contributors": rows}


@router.get("/signals")
async def signals(owner: str, name: str, user: Viewer, db: DB) -> dict[str, Any]:
    """Open issues and open pull requests (GitHub reads, first page only)."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    gh = get_container().github
    issues, prs = await asyncio.gather(
        gh.get_issues(repo.full_name, state="open", max_items=20),
        gh.get_pull_requests(repo.full_name, state="open", max_items=20),
    )
    return {
        "repo": repo.full_name,
        "open_issues": [{"number": i["number"], "title": i["title"], "url": i["url"]} for i in issues],
        "open_pull_requests": [{"number": p["number"], "title": p["title"], "url": p.get("url", "")} for p in prs],
        "note": "First 20 of each kind. Counts are not totals.",
    }


@router.get("/impact")
async def impact(owner: str, name: str, user: Viewer, db: DB, path: str, branch: str = "") -> dict[str, Any]:
    """What depends on one file: reverse reachability over the whole-repo graph."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    br = branch or repo.default_branch
    validate_ref(br)
    rows = await _rows(db, repo.id, br)
    if path not in {r.path for r in rows}:
        return {"target": path, "status": "unavailable", "reason": "path is not in the indexed files"}
    facts, _skipped = await _graph_facts(repo.full_name, rows, MAX_GRAPH_FILES)
    g = build_repo_graph(facts)
    symbol_file = {nid: n["path"] for nid, n in g["nodes"].items()}
    return {"status": "ok", **impact_of(path, g["edges"], symbol_file)}


class FileQuestionIn(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    question: str = Field(default="", max_length=1000)
    branch: str = ""


@router.post("/ask")
async def ask_about_file(owner: str, name: str, body: FileQuestionIn, user: Viewer, db: DB) -> dict[str, Any]:
    """Explain a file (or answer a question about it) with the configured LLM. The file text is sent to the model."""
    repo = await repo_svc.assert_repo_access(db, user, f"{owner}/{name}")
    br = body.branch or repo.default_branch
    validate_ref(br)
    c = get_container()
    f = await c.github.read_file(repo.full_name, body.path, br)
    if f["skipped"] or not f["content"]:
        return {"status": "unavailable", "reason": f["skipped"] or "file is empty", "answer": ""}
    text = redact(f["content"])[:30000]
    ask = body.question.strip() or "Explain what this file does, its main types and functions, and what depends on it."
    messages = [
        {
            "role": "system",
            "content": "You explain source code for an engineer. Answer only from the file given. If the file does not say, say so.",
        },
        {"role": "user", "content": f"File: {body.path} (branch {br})\n\n{text}\n\nQuestion: {ask}"},
    ]
    resp = await c.llm.chat(messages, temperature=0.0, purpose="explorer")
    return {
        "status": "ok",
        "path": body.path,
        "answer": resp.content,
        "model": resp.model,
        "truncated": len(f["content"]) > 30000,
    }
