from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from backend.schemas.common import ORM


class ConnectIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=300, description="owner/name or a github.com URL")


class GrantIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RepoOut(ORM):
    id: str
    full_name: str
    default_branch: str
    description: str
    language: str
    private: bool
    html_url: str
    summary: str = ""


class IndexIn(BaseModel):
    branch: str = Field(default="", max_length=200)
    mode: str = Field(default="incremental", pattern="^(incremental|full)$")


class IndexRunOut(ORM):
    id: str
    repo_id: str
    branch: str
    commit_sha: str
    status: str
    mode: str
    files_seen: int
    files_indexed: int
    files_removed: int
    chunks_added: int
    error: str
    created_at: datetime
    finished_at: datetime | None


class IndexStatusOut(BaseModel):
    branch: str
    indexed_commit: str
    head_commit: str
    stale: bool
    files: int
    chunks: int
    last_run: IndexRunOut | None


class TreeOut(BaseModel):
    commit_sha: str
    truncated: bool
    entries: list[dict[str, Any]]


class FileOut(BaseModel):
    path: str
    sha: str
    size: int
    content: str
    skipped: str
    language: str
    symbols: list[dict[str, Any]] = []
    imports: list[str] = []
