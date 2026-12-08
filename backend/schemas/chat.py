from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.common import ORM


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # identity comes ONLY from the verified token; user_id etc. => 422

    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = Field(default=None, max_length=32)
    repo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")
    branch: str | None = Field(default=None, max_length=200)
    mode: Literal["chat", "bug", "review", "ci"] = "chat"
    stack_trace: str | None = Field(default=None, max_length=20000)
    run_id: int | None = Field(default=None, ge=1)
    pr_number: int | None = Field(default=None, ge=1)


class ConversationOut(ORM):
    id: str
    title: str
    repo_full_name: str
    branch: str
    kind: str
    updated_at: datetime
    created_at: datetime


class MessageOut(ORM):
    id: str
    role: str
    content: str
    citations: list[dict[str, Any]]
    meta: dict[str, Any]
    created_at: datetime


class ConversationDetail(ConversationOut):
    state: dict[str, Any]
    messages: list[MessageOut]


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class MemoryOut(ORM):
    id: str
    kind: str
    title: str
    content: str
    repo_full_name: str
    trust: str
    created_at: datetime


class MemoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2000)
    repo: str = Field(default="", max_length=300)


class ApprovalOut(ORM):
    id: str
    repo_full_name: str
    action: str
    params: dict[str, Any]
    rationale: str
    status: str
    created_at: datetime


class McpCallIn(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")
    tool: str = Field(min_length=1, max_length=80)
    arguments: dict[str, Any] = Field(default_factory=dict)
