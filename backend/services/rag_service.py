from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import ValidationFailed
from backend.core.safety import safe_repo_path, validate_ref
from backend.models.tables import User
from backend.observability.tracing import span
from backend.rag.retrieval import RetrievalConfig, RetrievalResult, Retriever
from backend.rag.store import Filters
from backend.schemas.rag import SearchIn
from backend.services.container import get_container
from backend.services.repos import assert_repo_access


async def search(db: AsyncSession, user: User, body: SearchIn) -> RetrievalResult:
    repo = await assert_repo_access(db, user, body.repo)
    branch = body.branch or repo.default_branch
    validate_ref(branch)
    prefix = safe_repo_path(body.path_prefix) if body.path_prefix else None
    if body.languages and any(len(x) > 30 for x in body.languages):
        raise ValidationFailed("invalid language filter")
    c = get_container()
    cfg = RetrievalConfig(mode=body.mode, top_k=body.top_k, rewrite=body.rewrite, compress=body.compress)
    flt = Filters(repo=repo.full_name, branch=branch, languages=body.languages, path_prefix=prefix)
    with span("rag.retrieve", repo=repo.full_name, branch=branch, mode=body.mode, top_k=body.top_k):
        return await Retriever(c).retrieve(body.query, flt, cfg, llm=c.llm if body.rewrite else None)
