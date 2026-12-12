"""Settings and conversation-history services.

Rules enforced here, not only in the routes:
- every history and data query is scoped by the caller's user id; foreign ids raise NotFound;
- secrets are never returned: the GitHub token is stored encrypted and only a timestamp is exposed;
- provider keys are never echoed; test-connection reports only a status and a latency.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import shutil
import sqlite3
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.core.errors import NotFound, UpstreamError, ValidationFailed
from backend.database.base import utcnow
from backend.models.tables import AgentRun, Conversation, Memory, Message, User, UserSettings

THEMES = ("system", "light", "dark")
DENSITIES = ("comfortable", "compact")
BACKUP_NAME = re.compile(r"^devpilot-\d{8}-\d{6}\.db$")
GROQ_BASE = "https://api.groq.com/openai/v1"


# ----------------------------------------------------------------------------- crypto
def _fernet(settings: Settings) -> Fernet:
    digest = hashlib.sha256(b"devpilot-user-secrets:" + settings.signing_key).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(settings: Settings, value: str) -> str:
    return _fernet(settings).encrypt(value.encode()).decode()


def decrypt_secret(settings: Settings, token: str) -> str:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise UpstreamError("stored secret could not be decrypted; save it again") from e


# ----------------------------------------------------------------------------- preferences
async def get_or_create_settings(db: AsyncSession, user: User) -> UserSettings:
    row = await db.get(UserSettings, user.id)
    if row is None:
        row = UserSettings(user_id=user.id, theme="system", density="comfortable", github_token_enc="")
        db.add(row)
        await db.flush()
    return row


async def update_preferences(db: AsyncSession, user: User, *, theme: str | None, density: str | None) -> UserSettings:
    if theme is not None and theme not in THEMES:
        raise ValidationFailed("theme must be system, light or dark")
    if density is not None and density not in DENSITIES:
        raise ValidationFailed("density must be comfortable or compact")
    row = await get_or_create_settings(db, user)
    if theme is not None:
        row.theme = theme
    if density is not None:
        row.density = density
    row.updated_at = utcnow()
    return row


def github_token_status(row: UserSettings | None) -> dict[str, Any]:
    """Never includes the token or any part of it."""
    if row is None or not row.github_token_enc:
        return {"set": False, "set_at": None}
    return {"set": True, "set_at": row.github_token_set_at.isoformat() if row.github_token_set_at else None}


# ----------------------------------------------------------------------------- GitHub token
async def _github_login(settings: Settings, token: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(
                f"{settings.github_api_url.rstrip('/')}/user",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            )
    except httpx.HTTPError as e:
        raise UpstreamError(f"GitHub is unreachable ({type(e).__name__})") from e
    if r.status_code == 401:
        raise ValidationFailed("GitHub rejected this token")
    if r.status_code >= 400:
        raise UpstreamError(f"GitHub returned HTTP {r.status_code} for the token check")
    return str(r.json().get("login", ""))


async def set_github_token(settings: Settings, db: AsyncSession, user: User, token: str) -> dict[str, Any]:
    """Validates the token with GitHub, then stores it encrypted. The token is never returned."""
    token = token.strip()
    if not token:
        raise ValidationFailed("token is empty")
    await _github_login(settings, token)
    row = await get_or_create_settings(db, user)
    row.github_token_enc = encrypt_secret(settings, token)
    row.github_token_set_at = utcnow()
    return github_token_status(row)


async def clear_github_token(db: AsyncSession, user: User) -> dict[str, Any]:
    row = await get_or_create_settings(db, user)
    row.github_token_enc = ""
    row.github_token_set_at = None
    return github_token_status(row)


# ----------------------------------------------------------------------------- providers
def model_preference(settings: Settings) -> list[dict[str, str]]:
    """Order in which models are tried: OpenRouter free models first, then Groq."""
    order: list[dict[str, str]] = []
    for m in [settings.llm_model, *settings.fallback_models]:
        if m and m not in [x["model"] for x in order]:
            order.append({"provider": "openrouter", "model": m})
    for m in [x.strip() for x in settings.groq_models.split(",") if x.strip()]:
        order.append({"provider": "groq", "model": m})
    return order


def provider_status(settings: Settings) -> dict[str, Any]:
    """Configured or not. The key itself is never returned."""
    return {
        "openrouter": {
            "configured": bool(settings.openrouter_api_key.get_secret_value()),
            "base_url": settings.openrouter_base_url,
        },
        "groq": {"configured": bool(settings.groq_api_key.get_secret_value()), "base_url": GROQ_BASE},
        "model_order": model_preference(settings),
    }


async def test_provider(settings: Settings, provider: str) -> dict[str, Any]:
    """Calls the provider's model-list endpoint. Reports status and latency only."""
    if provider == "openrouter":
        key = settings.openrouter_api_key.get_secret_value()
        url = settings.openrouter_base_url.rstrip("/") + "/models"
    elif provider == "groq":
        key = settings.groq_api_key.get_secret_value()
        url = GROQ_BASE + "/models"
    else:
        raise ValidationFailed("provider must be openrouter or groq")
    if not key:
        return {"provider": provider, "status": "not_configured", "latency_ms": 0, "http_status": None}
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(url, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as e:
        return {"provider": provider, "status": "unreachable", "error": type(e).__name__, "latency_ms": 0}
    ms = int((time.monotonic() - t0) * 1000)
    status = "ok" if r.status_code == 200 else ("rejected" if r.status_code in (401, 403) else "error")
    return {"provider": provider, "status": status, "http_status": r.status_code, "latency_ms": ms}


# ----------------------------------------------------------------------------- history
def conversation_out(c: Conversation) -> dict[str, Any]:
    return {
        "id": c.id,
        "title": c.title,
        "repo_full_name": c.repo_full_name,
        "branch": c.branch,
        "kind": c.kind,
        "pinned": bool(c.pinned),
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def owned_conversation(db: AsyncSession, user: User, conv_id: str) -> Conversation:
    c = await db.get(Conversation, conv_id)
    if c is None or c.user_id != user.id:  # same answer for missing and foreign: no id enumeration
        raise NotFound("conversation not found")
    return c


async def list_history(
    db: AsyncSession,
    user: User,
    *,
    q: str = "",
    repo: str = "",
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    stmt = select(Conversation).where(Conversation.user_id == user.id)
    if q.strip():
        pat = _like_pattern(q.strip())
        stmt = stmt.where(
            Conversation.title.ilike(pat, escape="\\")
            | Conversation.messages.any(Message.content.ilike(pat, escape="\\"))
        )
    if repo:
        stmt = stmt.where(Conversation.repo_full_name == repo)
    if since is not None:
        stmt = stmt.where(Conversation.updated_at >= since)
    if until is not None:
        stmt = stmt.where(Conversation.updated_at < until)
    stmt = stmt.order_by(Conversation.pinned.desc(), Conversation.updated_at.desc()).limit(max(1, min(limit, 500)))
    return [conversation_out(c) for c in (await db.execute(stmt)).scalars()]


async def conversation_detail(db: AsyncSession, user: User, conv_id: str) -> dict[str, Any]:
    c = await owned_conversation(db, user, conv_id)
    await db.refresh(c, ["messages"])
    return {
        **conversation_out(c),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": m.citations,
                "meta": m.meta,
                "created_at": m.created_at.isoformat(),
            }
            for m in c.messages
        ],
        # Restores the repo context when the chat is reopened (repo, branch and mode).
        "reopen": {"repo": c.repo_full_name, "branch": c.branch, "mode": c.kind, "conversation_id": c.id},
    }


async def rename_conversation(db: AsyncSession, user: User, conv_id: str, title: str) -> dict[str, Any]:
    title = title.strip()
    if not title:
        raise ValidationFailed("title is empty")
    c = await owned_conversation(db, user, conv_id)
    c.title = title[:200]
    return conversation_out(c)


async def set_pinned(db: AsyncSession, user: User, conv_id: str, pinned: bool) -> dict[str, Any]:
    c = await owned_conversation(db, user, conv_id)
    c.pinned = pinned
    return conversation_out(c)


async def delete_conversation(db: AsyncSession, user: User, conv_id: str) -> None:
    c = await owned_conversation(db, user, conv_id)
    await db.delete(c)


def group_by_repo_and_date(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Groups conversation summaries by repo, then by calendar day of the last update (newest first)."""
    groups: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for it in items:
        groups[it["repo_full_name"] or "No repository"][it["updated_at"][:10]].append(it)
    out = []
    for repo, days in sorted(groups.items(), key=lambda kv: (kv[0] == "No repository", kv[0].lower())):
        out.append({"repo": repo, "days": [{"day": d, "items": days[d]} for d in sorted(days, reverse=True)]})
    return out


# ----------------------------------------------------------------------------- export / delete
def conversation_markdown(detail: dict[str, Any]) -> str:
    from backend.core.secrets_scan import redact

    lines = [
        f"# {redact(detail['title'])}",
        "",
        f"- Repository: {detail['repo_full_name'] or 'none'}",
        f"- Branch: {detail['branch'] or 'default'}",
        f"- Mode: {detail['kind']}",
        f"- Updated: {detail['updated_at']}",
        "",
    ]
    for m in detail["messages"]:
        lines += [f"## {m['role'].capitalize()} ({m['created_at']})", "", redact(m["content"]), ""]
        cites = m.get("citations") or []
        if cites:
            lines.append("Sources:")
            lines += [f"- {redact(str(c.get('path', c)))}" for c in cites]
            lines.append("")
    return "\n".join(lines)


def redact_json(obj: Any) -> str:
    import json

    from backend.core.secrets_scan import redact

    return redact(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


async def export_conversation(db: AsyncSession, user: User, conv_id: str, fmt: str) -> tuple[str, str]:
    """Returns (body, filename). fmt is 'md' or 'json'."""
    detail = await conversation_detail(db, user, conv_id)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "-", detail["title"])[:60].strip("-") or "conversation"
    if fmt == "md":
        return conversation_markdown(detail), f"{stem}.md"
    if fmt == "json":
        return redact_json(detail), f"{stem}.json"
    raise ValidationFailed("format must be md or json")


async def export_all_data(db: AsyncSession, user: User) -> dict[str, Any]:
    """Everything DevPilot holds about the signed-in user. The GitHub token is never included."""
    convs = (await db.execute(select(Conversation).where(Conversation.user_id == user.id))).scalars().all()
    details = [await conversation_detail(db, user, c.id) for c in convs]
    mems = (await db.execute(select(Memory).where(Memory.user_id == user.id))).scalars().all()
    row = await db.get(UserSettings, user.id)
    return {
        "exported_at": utcnow().isoformat(),
        "user": {"email": user.email, "name": user.name, "role": user.role},
        "preferences": {"theme": row.theme, "density": row.density} if row else {},
        "github_token": github_token_status(row),
        "conversations": details,
        "memories": [
            {
                "id": m.id,
                "kind": m.kind,
                "title": m.title,
                "content": m.content,
                "repo_full_name": m.repo_full_name,
                "trust": m.trust,
                "created_at": m.created_at.isoformat(),
            }
            for m in mems
        ],
    }


async def _delete_count(db: AsyncSession, stmt: Any) -> int:
    res = await db.execute(stmt)
    return int(getattr(res, "rowcount", 0) or 0)


async def delete_all_user_data(db: AsyncSession, user: User) -> dict[str, int]:
    """Deletes the caller's conversations (and their messages), memories, run records and preferences.

    Audit rows and LLM usage totals are kept (they are operational records, not user content)."""
    own = select(Conversation.id).where(Conversation.user_id == user.id)
    await _delete_count(db, delete(Message).where(Message.conversation_id.in_(own)))  # SQLite skips FK cascades
    convs = await _delete_count(db, delete(Conversation).where(Conversation.user_id == user.id))
    mems = await _delete_count(db, delete(Memory).where(Memory.user_id == user.id))
    runs = await _delete_count(db, delete(AgentRun).where(AgentRun.user_id == user.id))
    await _delete_count(db, delete(UserSettings).where(UserSettings.user_id == user.id))
    return {"conversations": convs, "memories": mems, "agent_runs": runs}


# ----------------------------------------------------------------------------- backups (ADMIN)
def _sqlite_path(settings: Settings) -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite"):
        return None
    raw = url.split("///", 1)[-1]
    return Path(raw).resolve() if raw and raw != ":memory:" else None


def _backup_dir(db_path: Path) -> Path:
    return db_path.parent / "backups"


def _backup_entry(p: Path) -> dict[str, Any]:
    st = p.stat()
    return {
        "name": p.name,
        "size_bytes": st.st_size,
        "created_at": datetime.fromtimestamp(st.st_mtime, tz=utcnow().tzinfo).isoformat(),
    }


def backup_status(settings: Settings) -> dict[str, Any]:
    db_path = _sqlite_path(settings)
    if db_path is None:
        return {"supported": False, "reason": "Manual backup is available for the SQLite database only.", "backups": []}
    bdir = _backup_dir(db_path)
    files = sorted(bdir.glob("devpilot-*.db")) if bdir.is_dir() else []
    backups = [_backup_entry(p) for p in reversed(files)]
    return {
        "supported": True,
        "database_file": db_path.name,
        "database_size_bytes": db_path.stat().st_size if db_path.exists() else 0,
        "backup_count": len(backups),
        "last_backup_at": backups[0]["created_at"] if backups else None,
        "backups": backups[:50],
    }


async def create_backup(settings: Settings) -> dict[str, Any]:
    """Online SQLite backup (sqlite3 backup API), consistent while the app keeps running."""
    db_path = _sqlite_path(settings)
    if db_path is None or not db_path.exists():
        raise ValidationFailed("backup needs an existing SQLite database file")
    bdir = _backup_dir(db_path)
    bdir.mkdir(parents=True, exist_ok=True)
    dest = bdir / f"devpilot-{utcnow().strftime('%Y%m%d-%H%M%S')}.db"

    def _copy() -> None:
        with sqlite3.connect(str(db_path)) as src, sqlite3.connect(str(dest)) as out:
            src.backup(out)

    await asyncio.to_thread(_copy)
    return _backup_entry(dest)


async def restore_backup(settings: Settings, name: str, confirm: str) -> dict[str, Any]:
    """Replaces the live database with a backup. Requires confirm == 'RESTORE'.

    A safety backup of the current file is taken first. Connections are disposed so the next request
    reopens the restored file."""
    if confirm != "RESTORE":
        raise ValidationFailed("type RESTORE to confirm")
    if not BACKUP_NAME.match(name):
        raise ValidationFailed("unknown backup name")
    db_path = _sqlite_path(settings)
    if db_path is None:
        raise ValidationFailed("restore is available for the SQLite database only")
    src = _backup_dir(db_path) / name
    if not src.is_file():
        raise NotFound("backup not found")
    safety = await create_backup(settings)
    from backend.database.session import dispose_engine

    await dispose_engine()
    shutil.copyfile(src, db_path)
    return {"restored": name, "safety_backup": safety["name"]}
