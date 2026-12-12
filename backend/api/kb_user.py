"""Per-user knowledge base (routes under /kb/me). Each user sees and changes only their own documents.

Reads need Viewer, writes need Developer. Every row lookup filters by owner_id, so another user's document
answers 404 and ids cannot be probed. A failed indexing keeps the row with its error so it can be retried.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from backend.api.deps import DB, Developer, Viewer
from backend.ingest.parsers import SUPPORTED_SUFFIXES
from backend.ingest.pipeline import ingest_file
from backend.models.tables import KbDocument
from backend.services.kb import get_kb
from backend.services.kb_user import MAX_BYTES, UrlRejected, doc_key, fetch_url, hybrid_search, name_from_url

router = APIRouter(prefix="/kb/me", tags=["knowledge-base-user"])


class UrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=6, ge=1, le=15)


def _row(d: KbDocument) -> dict[str, Any]:
    return {
        "id": d.id,
        "name": d.name,
        "source": d.source,
        "source_url": d.source_url,
        "size_bytes": d.size_bytes,
        "status": d.status,
        "chunks": d.chunks,
        "error": d.error,
        "indexed_at": d.indexed_at.isoformat() if d.indexed_at else None,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def _user_dir(owner_id: str) -> Path:
    path = get_kb().docs_dir / "users" / owner_id
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _owned(db: DB, owner_id: str, doc_id: str) -> KbDocument:
    row = (
        await db.execute(select(KbDocument).where(KbDocument.id == doc_id, KbDocument.owner_id == owner_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return row


async def _index(db: DB, row: KbDocument, path: Path) -> None:
    """Run the shared ingest pipeline for one owned document and record the outcome on its row."""
    kb = get_kb()
    row.status = "indexing"
    row.error = ""
    await db.flush()
    try:
        result = await ingest_file(path, kb.store, kb.embedder, key=doc_key(row.owner_id, row.name))
    except Exception as e:  # the row must end in a known state, whatever the embedder raised
        row.status, row.error = "failed", f"indexing failed ({type(e).__name__})"
        return
    if result.status == "error":
        row.status, row.error = "failed", result.detail
        return
    row.status = "ready"
    row.chunks = result.chunks
    row.indexed_at = dt.datetime.now(dt.UTC)


@router.get("/documents")
async def list_my_documents(user: Viewer, db: DB) -> dict[str, Any]:
    rows = (
        (await db.execute(select(KbDocument).where(KbDocument.owner_id == user.id).order_by(KbDocument.name)))
        .scalars()
        .all()
    )
    return {"documents": [_row(r) for r in rows], "count": len(rows)}


@router.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_my_document(file: UploadFile, user: Developer, db: DB) -> dict[str, Any]:
    name = (file.filename or "").strip()
    if Path(name).name != name or not name or Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Use a PDF, DOCX, Markdown or text file.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The file is larger than 20 MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    row = (
        await db.execute(select(KbDocument).where(KbDocument.owner_id == user.id, KbDocument.name == name))
    ).scalar_one_or_none()
    if row is None:
        row = KbDocument(owner_id=user.id, name=name, source="upload")
        db.add(row)
    row.size_bytes = len(data)
    path = _user_dir(user.id) / name
    path.write_bytes(data)
    await _index(db, row, path)
    await db.commit()
    return _row(row)


async def _fetch_into(db: DB, row: KbDocument, url: str) -> None:
    """Download a URL into the owner's folder, then index it. Download failures become a failed row."""
    try:
        name, data = await fetch_url(url)
    except UrlRejected as e:
        row.status, row.error = "failed", str(e)
        return
    row.name, row.size_bytes = name, len(data)
    path = _user_dir(row.owner_id) / name
    path.write_bytes(data)
    await _index(db, row, path)


@router.post("/documents/url", status_code=status.HTTP_201_CREATED)
async def add_my_document_by_url(body: UrlIn, user: Developer, db: DB) -> dict[str, Any]:
    url = body.url.strip()
    try:
        name = name_from_url(url)
    except UrlRejected as e:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(e)) from e
    row = KbDocument(owner_id=user.id, name=name, source="url", source_url=url)
    db.add(row)
    await db.flush()
    await _fetch_into(db, row, url)
    await db.commit()
    return _row(row)


@router.post("/documents/{doc_id}/retry")
async def retry_my_document(doc_id: str, user: Developer, db: DB) -> dict[str, Any]:
    row = await _owned(db, user.id, doc_id)
    if row.source == "url":
        await _fetch_into(db, row, row.source_url)
    else:
        path = _user_dir(user.id) / row.name
        if not path.is_file():
            row.status, row.error = "failed", "the stored file is missing; upload it again"
        else:
            await _index(db, row, path)
    await db.commit()
    return _row(row)


@router.delete("/documents/{doc_id}")
async def delete_my_document(doc_id: str, user: Developer, db: DB) -> dict[str, Any]:
    row = await _owned(db, user.id, doc_id)
    removed = get_kb().store.delete_file(doc_key(user.id, row.name))
    (_user_dir(user.id) / row.name).unlink(missing_ok=True)
    name = row.name
    await db.delete(row)
    await db.commit()
    return {"name": name, "chunks_removed": removed}


@router.post("/search")
async def search_my_documents(body: SearchIn, user: Viewer, db: DB) -> dict[str, Any]:
    """Retrieval playground: dense, BM25 and fused ranks over the caller's ready documents only."""
    rows = (
        (await db.execute(select(KbDocument).where(KbDocument.owner_id == user.id, KbDocument.status == "ready")))
        .scalars()
        .all()
    )
    keys = [doc_key(user.id, r.name) for r in rows]
    kb = get_kb()
    hits = await hybrid_search(body.query, keys, kb.store, kb.embedder, k=body.k)
    return {"query": body.query, "documents_searched": len(keys), "hits": hits}
