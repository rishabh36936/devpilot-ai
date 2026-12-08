"""Short-term memory: conversation messages + per-conversation investigation state (selected repo/branch, tool results)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import NotFound
from backend.database.base import utcnow
from backend.models.tables import Conversation, Message


async def get_owned_conversation(db: AsyncSession, user_id: str, conv_id: str) -> Conversation:
    c = await db.get(Conversation, conv_id)
    if c is None or c.user_id != user_id:  # same error for missing and foreign: no enumeration of other users' ids
        raise NotFound("conversation not found")
    return c


async def history(db: AsyncSession, conv_id: str, n: int = 8) -> list[dict[str, str]]:
    rows = (
        (
            await db.execute(
                select(Message).where(Message.conversation_id == conv_id).order_by(Message.created_at.desc()).limit(n)
            )
        )
        .scalars()
        .all()
    )
    return [{"role": m.role, "content": m.content[:3000]} for m in reversed(rows)]


def merge_state(conv: Conversation, **updates: Any) -> None:
    conv.state = {**(conv.state or {}), **updates}
    conv.updated_at = utcnow()
