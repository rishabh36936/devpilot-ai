from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select

from backend.api.deps import DB, Viewer
from backend.models.tables import IndexedFile
from backend.schemas.rag import HitOut, SearchIn, SearchOut, VectorStats
from backend.services import rag_service
from backend.services.container import get_container
from backend.services.repos import accessible_repos

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/search", response_model=SearchOut)
async def search(body: SearchIn, user: Viewer, db: DB) -> SearchOut:
    rr = await rag_service.search(db, user, body)
    hits = [
        HitOut(
            **{
                **h.citation(i + 1),
                "text": h.text,
                "dense_rank": h.dense_rank,
                "sparse_rank": h.sparse_rank,
                "rerank_logit": h.rerank_logit,
            }
        )
        for i, h in enumerate(rr.hits)
    ]
    return SearchOut(
        query_class=rr.query_class,
        queries=rr.queries,
        evidence_ok=rr.evidence_ok,
        evidence_note=rr.evidence_note,
        timings_ms=rr.timings_ms,
        config=rr.config,
        hits=hits,
    )


@router.get("/stats", response_model=VectorStats)
async def stats(_: Viewer) -> dict:
    return await get_container().store.stats()


@router.get("/overview")
async def overview(user: Viewer, db: DB) -> dict:
    repos = await accessible_repos(db, user)
    ids = [r.id for r in repos]
    files = chunks = 0
    if ids:
        row = (
            await db.execute(
                select(func.count(), func.coalesce(func.sum(IndexedFile.chunk_count), 0)).where(
                    IndexedFile.repo_id.in_(ids)
                )
            )
        ).one()
        files, chunks = int(row[0]), int(row[1])
    return {
        "repos": len(repos),
        "indexed_files": files,
        "indexed_chunks": chunks,
        "vector": await get_container().store.stats(),
    }
