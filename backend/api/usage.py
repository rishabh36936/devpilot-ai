"""Usage dashboard (/usage/dashboard). Any signed-in user sees their own usage; scope=all needs ADMIN."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from backend.api.deps import DB, SettingsDep, Viewer
from backend.models.tables import IndexRun, KbDocument, User
from backend.services import usage as usage_svc

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/dashboard")
async def usage_dashboard(
    user: Viewer,
    db: DB,
    settings: SettingsDep,
    days: int = Query(14, ge=1, le=90),
    scope: str = Query("me", pattern="^(me|all)$"),
) -> dict[str, Any]:
    if scope == "all" and user.role != "ADMIN":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Workspace usage needs the ADMIN role.")
    all_users = scope == "all"
    emails: dict[str, str] = {}
    if all_users:
        emails = {u.id: u.email for u in (await db.execute(select(User))).scalars().all()}
    data = await usage_svc.dashboard(
        db, settings, user_id=None if all_users else user.id, days=days, user_emails=emails
    )
    # Indexing jobs: repo index runs (IndexRun.started_by) and document indexing (KbDocument), by status.
    run_q = select(IndexRun.status, func.count()).group_by(IndexRun.status)
    doc_q = select(KbDocument.status, func.count()).group_by(KbDocument.status)
    if not all_users:
        run_q = run_q.where(IndexRun.started_by == user.id)
        doc_q = doc_q.where(KbDocument.owner_id == user.id)
    data["indexing_jobs"] = {
        "repo_runs": {s: n for s, n in (await db.execute(run_q)).all()},
        "documents": {s: n for s, n in (await db.execute(doc_q)).all()},
    }
    return data
