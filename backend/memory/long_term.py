"""Long-term memory (PostgreSQL), scoped per user and repository. Retrieved repo content is never auto-trusted."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.secrets_scan import redact
from backend.models.tables import Memory

KINDS = ("preference", "investigation", "repo_summary", "resolved_issue", "frequent_repo")


async def remember(
    db: AsyncSession,
    *,
    user_id: str,
    kind: str,
    title: str,
    content: str,
    repo: str = "",
    trust: str = "derived",
    data: dict[str, Any] | None = None,
    replace_same_title: bool = False,
) -> Memory:
    if kind not in KINDS:
        raise ValueError(f"unknown memory kind {kind}")
    title, content = redact(title)[:300], redact(content)[:6000]  # never persist raw secrets
    if replace_same_title:
        await db.execute(
            delete(Memory).where(
                Memory.user_id == user_id, Memory.kind == kind, Memory.title == title, Memory.repo_full_name == repo
            )
        )
    m = Memory(
        user_id=user_id, kind=kind, title=title, content=content, repo_full_name=repo, trust=trust, data=data or {}
    )
    db.add(m)
    await db.flush()
    return m


async def recall_context(db: AsyncSession, user_id: str, repo: str, limit: int = 6) -> str:
    """Compact, clearly-labelled memory block for prompts (scoped to this user, and this repo or global)."""
    rows = (
        (
            await db.execute(
                select(Memory)
                .where(
                    Memory.user_id == user_id,
                    Memory.repo_full_name.in_([repo, ""]),
                    Memory.kind.in_(["preference", "repo_summary", "resolved_issue", "investigation"]),
                )
                .order_by(Memory.created_at.desc())
                .limit(40)
            )
        )
        .scalars()
        .all()
    )
    prefs = [m for m in rows if m.kind == "preference"][:3]
    summ = [m for m in rows if m.kind == "repo_summary" and m.repo_full_name == repo][:1]
    rest = [m for m in rows if m.kind in ("resolved_issue", "investigation") and m.repo_full_name == repo][
        : max(0, limit - len(prefs) - len(summ))
    ]
    lines = [f"- ({m.kind}, trust={m.trust}) {m.title}: {m.content[:300]}" for m in [*prefs, *summ, *rest]]
    return "\n".join(lines)


async def list_memories(db: AsyncSession, user_id: str, repo: str = "", kind: str = "") -> list[Memory]:
    q = select(Memory).where(Memory.user_id == user_id).order_by(Memory.created_at.desc(), Memory.id.desc()).limit(500)
    if repo:
        q = q.where(Memory.repo_full_name == repo)
    if kind:
        q = q.where(Memory.kind == kind)
    return list((await db.execute(q)).scalars())


async def delete_memory(db: AsyncSession, user_id: str, memory_id: str) -> bool:
    r = await db.execute(delete(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
    return bool(r.rowcount)  # type: ignore[attr-defined]


async def delete_all(db: AsyncSession, user_id: str) -> int:
    r = await db.execute(delete(Memory).where(Memory.user_id == user_id))
    return int(r.rowcount or 0)  # type: ignore[attr-defined]
