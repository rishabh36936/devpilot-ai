"""Knowledge-base API (spec 002, slice 4): documents, indexing, and a streamed, tool-aware ask.

Every route requires a signed-in user. Reads need Viewer. Uploads, re-indexing, and deletes need Developer.
Errors use FastAPI's {"detail": ...} shape. The ask endpoint streams Server-Sent Events.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.agent.loop import run_agent
from backend.answer.grounded import ERROR_TEXT
from backend.api.deps import Developer, Viewer
from backend.ingest.parsers import SUPPORTED_SUFFIXES
from backend.ingest.pipeline import ingest_directory, ingest_file
from backend.retrieve.search import retrieve
from backend.services.kb import get_kb

log = logging.getLogger(__name__)
router = APIRouter(prefix="/kb", tags=["knowledge-base"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_QUESTION_CHARS = 2000


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


def _safe_name(filename: str | None) -> str:
    name = Path(filename or "").name.strip()
    if not name or name in {".", ".."}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A file name is required.")
    if name.startswith("user:"):  # reserved for per-user documents (see /kb/me)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That file name is reserved.")
    if Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Unsupported type. Use PDF, DOCX, MD, or TXT.")
    return name


def _result_dict(result: Any) -> dict[str, Any]:
    return {"file": result.file, "status": result.status, "chunks": result.chunks, "detail": result.detail}


@router.get("/stats")
async def stats(_: Viewer) -> dict[str, Any]:
    s = get_kb().store.stats()
    return {"documents": s.documents, "chunks": s.chunks}


@router.get("/documents")
async def list_documents(_: Viewer) -> dict[str, Any]:
    # Per-user documents (keys prefixed "user:") belong to /kb/me and never appear in the shared library.
    rows = [r for r in get_kb().store.file_summaries() if not r["file"].startswith("user:")]
    on_disk = {p.name for p in get_kb().docs_dir.iterdir() if p.is_file()}
    for row in rows:
        row["on_disk"] = row["file"] in on_disk
    return {"documents": rows, "count": len(rows)}


@router.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(file: UploadFile, _: Developer) -> dict[str, Any]:
    kb = get_kb()
    name = _safe_name(file.filename)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File is larger than 20 MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    (kb.docs_dir / name).write_bytes(data)
    result = await ingest_file(kb.docs_dir / name, kb.store, kb.embedder)
    if result.status == "error":
        # Keep the bytes out of the library when they cannot be indexed.
        (kb.docs_dir / name).unlink(missing_ok=True)
        raise HTTPException(422, result.detail)
    return _result_dict(result)


@router.post("/ingest")
async def reindex_all(_: Developer) -> dict[str, Any]:
    kb = get_kb()
    results = await ingest_directory(kb.docs_dir, kb.store, kb.embedder)
    s = kb.store.stats()
    return {
        "results": [_result_dict(r) for r in results],
        "documents": s.documents,
        "chunks": s.chunks,
    }


@router.delete("/documents/{file}", status_code=status.HTTP_200_OK)
async def delete_document(file: str, _: Developer) -> dict[str, Any]:
    kb = get_kb()
    name = _safe_name(file)
    removed = kb.store.delete_file(name)
    if removed == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No indexed document named '" + name + "'.")
    (kb.docs_dir / name).unlink(missing_ok=True)
    return {"file": name, "chunks_removed": removed}


def _sse(event: str, data: dict[str, Any]) -> str:
    return "event: " + event + "\ndata: " + json.dumps(data, default=str) + "\n\n"


@router.post("/ask")
async def ask(body: AskIn, user: Viewer) -> StreamingResponse:
    kb = get_kb()
    question = body.question.strip()

    async def stream() -> AsyncIterator[str]:
        started = time.perf_counter()
        try:
            retrieval = await retrieve(question, kb.store, kb.embedder)
            # Shared-library answers must not quote another user's private documents.
            kept = [h for h in retrieval.hits if not h.file.startswith("user:")]
            retrieval = replace(retrieval, hits=kept, grounded=bool(kept))
        except Exception:
            log.exception("retrieval failed")
            error_final: dict[str, Any] = {
                "type": "final",
                "status": "error",
                "text": ERROR_TEXT,
                "citations": [],
                "tools_used": [],
            }
            yield _sse("final", error_final)
            kb.append_history({"question": question, "status": "error", "user": user.email})
            return

        hits = [
            {
                "file": h.file,
                "page": h.page,
                "chunk_index": h.chunk_index,
                "score": round(h.score, 4),
                "snippet": h.text[:240],
            }
            for h in retrieval.hits
        ]
        yield _sse(
            "retrieval",
            {
                "type": "retrieval",
                "grounded": retrieval.grounded,
                "best_score": round(retrieval.best_score, 4),
                "hits": hits,
            },
        )
        final: dict[str, Any] = {}
        async for event in run_agent(question, retrieval, kb.llm, kb.registry):
            yield _sse(str(event["type"]), event)
            if event["type"] == "final":
                final = event
        kb.append_history(
            {
                "question": question,
                "status": final.get("status", "error"),
                "answer": str(final.get("text", ""))[:4000],
                "citations": len(final.get("citations", [])),
                "tools_used": final.get("tools_used", []),
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "user": user.email,
            }
        )

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/history")
async def history(_: Viewer, limit: int = 50) -> dict[str, Any]:
    rows = get_kb().read_history(limit=min(max(limit, 1), 200))
    return {"items": rows, "count": len(rows)}


@router.get("/tools")
async def tools(_: Viewer) -> dict[str, Any]:
    items = [t["function"] for t in get_kb().registry.openai_schema()]
    return {"tools": items, "count": len(items)}
