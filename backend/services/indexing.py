"""Repository indexing: tree diff by blob SHA -> fetch changed files -> scan/redact -> parse -> embed -> Qdrant."""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from typing import Any

from sqlalchemy import delete, select

from backend.core.config import Settings
from backend.core.secrets_scan import find_secrets, redact
from backend.database.base import utcnow
from backend.database.session import session_scope
from backend.models.tables import IndexedFile, IndexRun, Repository
from backend.observability.logging import get_logger
from backend.rag.embeddings import expand_identifiers  # noqa: F401  (re-exported for tests)
from backend.rag.filters import detect_language, should_index
from backend.rag.parsing import parse_file
from backend.rag.store import Filters, path_prefixes, point_id
from backend.services.container import Container

log = get_logger("indexing")
BATCH_FILES = 48
# Extensionless plain-text files (README, LICENSE, ...) are common in small repos and carry useful context.
PLAIN_TEXT_NAMES = {"README", "LICENSE", "NOTICE", "CHANGELOG", "CONTRIBUTING", "AUTHORS", "TODO", "COPYING"}


def _is_plain_text(path: str) -> bool:
    base = path.rsplit("/", 1)[-1]
    return "." not in base and base.split("-")[0].upper() in PLAIN_TEXT_NAMES


def classify(path: str, size: int, max_bytes: int) -> tuple[bool, str]:
    ok, reason = should_index(path, size, max_bytes)
    if not ok and reason == "unsupported type" and _is_plain_text(path):
        if size > max_bytes:
            return False, "too large"
        return (size > 0), ("" if size > 0 else "empty")
    return ok, reason


def language_of(path: str) -> str:
    return detect_language(path) or ("text" if _is_plain_text(path) else "")


def embed_text(repo: str, path: str, symbol: str, ctype: str, text: str) -> str:
    """Contextual chunk header improves retrieval of short/ambiguous chunks."""
    head = f"{repo} | {path}" + (f" | {symbol}" if symbol else "") + f" | {ctype}"
    return f"{head}\n{text}"


async def start_index(c: Container, repo_id: str, branch: str, user_id: str, *, mode: str = "incremental") -> str:
    async with session_scope() as db:
        run = IndexRun(repo_id=repo_id, branch=branch, mode=mode, started_by=user_id, status="running")
        db.add(run)
        await db.flush()
        run_id = run.id
    task = asyncio.create_task(_run_guarded(c, run_id))
    c.index_tasks[run_id] = task
    task.add_done_callback(lambda _t: c.index_tasks.pop(run_id, None))
    return run_id


async def fail_orphaned_runs() -> int:
    """Runs left 'running' by a previous process (restart/crash) can never finish; mark them failed."""
    async with session_scope() as db:
        rows = (await db.execute(select(IndexRun).where(IndexRun.status == "running"))).scalars().all()
        for r in rows:
            r.status, r.error, r.finished_at = "failed", "interrupted by server restart; re-run indexing", utcnow()
        from backend.models.tables import AgentRun

        stale = (await db.execute(select(AgentRun).where(AgentRun.status == "running"))).scalars().all()
        for a in stale:
            a.status = "failed"
        return len(rows) + len(stale)


async def _run_guarded(c: Container, run_id: str) -> None:
    try:
        await run_index(c, run_id)
    except asyncio.CancelledError:
        await _finish(run_id, "failed", "cancelled")
        raise
    except Exception as e:
        log.error("index_failed", run_id=run_id, error=f"{type(e).__name__}: {e}")
        await _finish(run_id, "failed", redact(f"{type(e).__name__}: {e}")[:500])


async def _finish(run_id: str, status: str, error: str = "", **counts: Any) -> None:
    async with session_scope() as db:
        run = await db.get(IndexRun, run_id)
        if run:
            run.status, run.error, run.finished_at = status, error, utcnow()
            for k, v in counts.items():
                setattr(run, k, v)


async def run_index(c: Container, run_id: str) -> IndexRun:
    s: Settings = c.settings
    t0 = time.monotonic()
    async with session_scope() as db:
        run = await db.get(IndexRun, run_id)
        assert run is not None
        repo = await db.get(Repository, run.repo_id)
        assert repo is not None
        full_name, branch, mode = repo.full_name, run.branch, run.mode

    tree = await c.github.get_tree(full_name, branch)
    commit_sha = tree["commit_sha"]
    candidates: dict[str, dict[str, Any]] = {}
    skip_reasons: Counter[str] = Counter()
    for e in tree["entries"]:
        if e["type"] != "file":
            continue
        ok, reason = classify(e["path"], e["size"], s.max_file_bytes)
        if ok:
            candidates[e["path"]] = e
        else:
            skip_reasons[reason or "other"] += 1
    skipped = sum(skip_reasons.values())
    truncated_note = ""
    if skipped:
        truncated_note = f"{skipped} file(s) skipped: " + ", ".join(f"{k} {v}" for k, v in skip_reasons.most_common())
    if len(candidates) > s.max_files_per_index:
        keep = sorted(candidates)[: s.max_files_per_index]
        truncated_note += ("; " if truncated_note else "") + (
            f"limited to {s.max_files_per_index} of {len(candidates)} indexable files"
        )
        candidates = {k: candidates[k] for k in keep}
    if tree["truncated"]:
        truncated_note += " (GitHub tree was truncated)"

    async with session_scope() as db:
        rows = (
            (await db.execute(select(IndexedFile).where(IndexedFile.repo_id == repo.id, IndexedFile.branch == branch)))
            .scalars()
            .all()
        )
        existing = {r.path: r.blob_sha for r in rows}
    removed = [p for p in existing if p not in candidates]
    # SQLite says files are indexed, but the active vector collection may be empty (e.g. after switching the
    # embedding provider or collection). Skipping by blob SHA alone would then leave the repo unsearchable.
    # Checked per repo+branch: other repos may still have vectors while this one lost its own.
    store_empty = False
    if existing:
        have = int(await c.store.count(Filters(repo=full_name, branch=branch)))
        store_empty = have < max(1, len(existing) // 2)  # every indexed file has at least one chunk
    if store_empty:
        log.warning("index_store_empty_reembed_all", repo=full_name, branch=branch, files=len(existing))
    todo = [p for p, e in candidates.items() if mode == "full" or store_empty or existing.get(p) != e["sha"]]
    log.info(
        "index_plan",
        repo=full_name,
        branch=branch,
        commit=commit_sha[:8],
        candidates=len(candidates),
        todo=len(todo),
        removed=len(removed),
        skipped=skipped,
    )

    if removed:
        await c.store.delete_files(full_name, branch, removed)
        async with session_scope() as db:
            await db.execute(
                delete(IndexedFile).where(
                    IndexedFile.repo_id == repo.id, IndexedFile.branch == branch, IndexedFile.path.in_(removed)
                )
            )

    sem = asyncio.Semaphore(16)

    async def fetch(p: str) -> tuple[str, str | None]:
        async with sem:
            try:
                return p, await c.github.read_blob(full_name, candidates[p]["sha"])
            except Exception as e:  # one bad file must not abort the run
                log.warning("fetch_failed", path=p, error=type(e).__name__)
                return p, None

    files_indexed = chunks_added = redacted_files = files_failed = 0

    def fetch_batch(i: int) -> asyncio.Task[list[tuple[str, str | None]]]:
        return asyncio.ensure_future(asyncio.gather(*(fetch(p) for p in todo[i : i + BATCH_FILES])))  # type: ignore[arg-type]

    nxt = fetch_batch(0) if todo else None
    for i in range(0, len(todo), BATCH_FILES):
        assert nxt is not None
        batch = await nxt
        # prefetch the next batch from GitHub while this one is parsed/embedded/upserted
        nxt = fetch_batch(i + BATCH_FILES) if i + BATCH_FILES < len(todo) else None
        await c.store.delete_files(full_name, branch, [p for p, _ in batch])
        ids: list[str] = []
        payloads: list[dict[str, Any]] = []
        texts: list[str] = []
        sparse_texts: list[str] = []
        file_rows: list[IndexedFile] = []
        for path, content in batch:
            if content is None:
                files_failed += 1
                continue
            if find_secrets(content):
                content = redact(content)
                redacted_files += 1
            lang = language_of(path)
            pf = parse_file(path, lang, content)
            for n, ch in enumerate(pf.chunks):
                ids.append(point_id(full_name, branch, path, n))
                texts.append(embed_text(full_name, path, ch.symbol, ch.chunk_type, ch.text))
                sparse_texts.append(f"{path} {ch.symbol} {ch.text}")
                payloads.append(
                    {
                        "repo": full_name,
                        "branch": branch,
                        "commit_sha": commit_sha,
                        "path": path,
                        "path_prefixes": path_prefixes(path),
                        "language": lang,
                        "symbol": ch.symbol,
                        "chunk_type": ch.chunk_type,
                        "start_line": ch.start_line,
                        "end_line": ch.end_line,
                        "text": ch.text,
                        "blob_sha": candidates[path]["sha"],
                    }
                )
            file_rows.append(
                IndexedFile(
                    repo_id=repo.id,
                    branch=branch,
                    path=path,
                    blob_sha=candidates[path]["sha"],
                    commit_sha=commit_sha,
                    language=lang,
                    size=len(content),
                    chunk_count=len(pf.chunks),
                    symbols=[s_.name for s_ in pf.symbols][:300],
                    imports=pf.imports[:200],
                )
            )
        if texts:
            dense, sparse = await asyncio.gather(
                c.dense.embed_documents(texts), c.sparse.encode_documents(sparse_texts)
            )
            await c.store.upsert(ids, dense, sparse, payloads)
        async with session_scope() as db:
            if file_rows:
                await db.execute(
                    delete(IndexedFile).where(
                        IndexedFile.repo_id == repo.id,
                        IndexedFile.branch == branch,
                        IndexedFile.path.in_([fr.path for fr in file_rows]),
                    )
                )
                db.add_all(file_rows)
            run = await db.get(IndexRun, run_id)
            assert run is not None
            run.files_indexed = files_indexed = files_indexed + len(file_rows)
            run.chunks_added = chunks_added = chunks_added + len(texts)
            run.files_seen = len(candidates)
            run.commit_sha = commit_sha
        log.info("index_progress", done=files_indexed, total=len(todo))

    note = "; ".join(
        x
        for x in (
            truncated_note,
            f"info: {redacted_files} file(s) had secrets redacted before indexing" if redacted_files else "",
            f"failed: {files_failed} file(s) could not be fetched from GitHub; rerun indexing to retry"
            if files_failed
            else "",
        )
        if x
    )
    await _finish(
        run_id,
        "failed" if files_failed else "done",
        note,
        files_seen=len(candidates),
        files_indexed=files_indexed,
        files_removed=len(removed),
        chunks_added=chunks_added,
        commit_sha=commit_sha,
    )
    log.info(
        "index_done", repo=full_name, files=files_indexed, chunks=chunks_added, seconds=round(time.monotonic() - t0, 1)
    )
    async with session_scope() as db:
        return await db.get(IndexRun, run_id)  # type: ignore[return-value]
