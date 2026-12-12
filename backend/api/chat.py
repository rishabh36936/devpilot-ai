from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backend.api.deps import DB, Viewer
from backend.core.errors import NotFound
from backend.core.secrets_scan import redact
from backend.memory import long_term, short_term
from backend.models.tables import Conversation
from backend.observability.logging import get_logger
from backend.repositories.users import audit
from backend.schemas.chat import ChatIn, ConversationDetail, ConversationOut, MemoryIn, MemoryOut, RenameIn
from backend.services import chat as chat_svc

router = APIRouter(tags=["chat"])
log = get_logger("api.chat")


@router.post("/chat/stream")
async def chat_stream(body: ChatIn, request: Request, user: Viewer, db: DB) -> StreamingResponse:
    """Server-sent events: run_start, route, agent_start, tool_call, tool_result, retrieval, token, citations, approval_request, done."""
    prep = await chat_svc.prepare(db, user, body)
    await audit(db, action="chat.run", user=user, resource=body.repo or "", detail={"mode": body.mode})
    await db.commit()
    return StreamingResponse(
        chat_svc.stream_run(body, prep, is_disconnected=request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/conversations", response_model=list[ConversationOut])
async def list_conversations(user: Viewer, db: DB, limit: int = 100) -> list[Conversation]:
    q = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(max(1, min(limit, 500)))
    )
    return list((await db.execute(q)).scalars())


@router.get("/chat/conversations/{conv_id}", response_model=ConversationDetail)
async def get_conversation(conv_id: str, user: Viewer, db: DB) -> Any:
    conv = await short_term.get_owned_conversation(db, user.id, conv_id)
    await db.refresh(conv, ["messages"])
    return conv


@router.patch("/chat/conversations/{conv_id}", response_model=ConversationOut)
async def rename(conv_id: str, body: RenameIn, user: Viewer, db: DB) -> Conversation:
    conv = await short_term.get_owned_conversation(db, user.id, conv_id)
    conv.title = redact(body.title)
    return conv


@router.delete("/chat/conversations/{conv_id}", status_code=204)
async def delete_conversation(conv_id: str, user: Viewer, db: DB) -> None:
    conv = await short_term.get_owned_conversation(db, user.id, conv_id)
    await db.delete(conv)
    await audit(db, action="history.delete", user=user, resource=conv_id)


@router.delete("/chat/conversations", status_code=204)
async def delete_all_conversations(user: Viewer, db: DB) -> None:
    ids = (await db.execute(select(Conversation.id).where(Conversation.user_id == user.id))).scalars().all()
    for cid in ids:
        c = await db.get(Conversation, cid)
        if c:
            await db.delete(c)
    await audit(db, action="history.delete_all", user=user, detail={"count": len(ids)})


@router.get("/memory", response_model=list[MemoryOut])
async def memories(user: Viewer, db: DB, repo: str = "", kind: str = "") -> Any:
    return await long_term.list_memories(db, user.id, repo, kind)


@router.post("/memory", response_model=MemoryOut)
async def add_preference(body: MemoryIn, user: Viewer, db: DB) -> Any:
    return await long_term.remember(
        db, user_id=user.id, kind="preference", title=body.title, content=body.content, repo=body.repo, trust="user"
    )


@router.delete("/memory/{memory_id}", status_code=204)
async def delete_memory(memory_id: str, user: Viewer, db: DB) -> None:
    if not await long_term.delete_memory(db, user.id, memory_id):
        raise NotFound("memory not found")


@router.delete("/memory", status_code=204)
async def delete_all_memory(user: Viewer, db: DB) -> None:
    await long_term.delete_all(db, user.id)
    await audit(db, action="memory.delete_all", user=user)
