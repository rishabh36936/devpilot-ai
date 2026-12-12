"""MCP servers page API: list servers, their tools and resources, call tools, and read call logs.

The built-in DevPilot server is reached through the existing Toolbox (signed context token, server-side ACL).
Servers a user connects are contacted WITHOUT the DevPilot context token, so no identity or role is sent to them.
Connecting a server needs Developer. Only the owner can see, call or remove their server. Every call is logged
to audit_log (action mcp.call_log) with redacted inputs and a truncated output.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from backend.agents.mcp_client import Toolbox
from backend.api.deps import DB, Developer, Viewer
from backend.api.ops import READ_ONLY_TOOLS, _toolbox
from backend.core.secrets_scan import redact
from backend.models.tables import AuditLog, McpServer
from backend.services.kb_user import UrlRejected, assert_public_host
from backend.services.repos import assert_repo_access

router = APIRouter(prefix="/mcp/servers", tags=["mcp"])
BUILTIN = "builtin"
OUTPUT_LIMIT = 4000
CALL_TIMEOUT_S = 20.0


class ServerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=8, max_length=500)


class CallIn(BaseModel):
    tool: str = Field(min_length=1, max_length=100)
    arguments: dict[str, Any] = Field(default_factory=dict)
    repo: str = ""  # required for built-in tools (their ACL is per repository)


def _server_row(s: McpServer) -> dict[str, Any]:
    return {"id": s.id, "name": s.name, "url": s.url, "kind": "user"}


def _to_jsonable(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, list):
        return [_to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    return obj


async def _with_user_server(url: str, action: Any) -> Any:
    """Open a session to a user-connected server (no DevPilot token) and run `action(session)`."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async def run() -> Any:
        async with streamablehttp_client(url, timeout=CALL_TIMEOUT_S) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await action(session)

    try:
        return await asyncio.wait_for(run(), timeout=CALL_TIMEOUT_S + 5)
    except Exception as e:  # any transport failure is reported as a 502, never raised raw
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"The server did not answer ({type(e).__name__}).") from e


async def _owned_server(db: DB, owner_id: str, server_id: str) -> McpServer:
    row = (
        await db.execute(select(McpServer).where(McpServer.id == server_id, McpServer.owner_id == owner_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Server not found.")
    return row


async def _builtin_tools(db: DB, user: Any) -> list[dict[str, Any]]:
    box: Toolbox = await _toolbox(db, user)
    return [
        {
            "name": s["function"]["name"],
            "description": s["function"]["description"],
            "input_schema": s["function"]["parameters"],
        }
        for s in box.openai_specs()
    ]


@router.get("")
async def list_servers(user: Viewer, db: DB) -> dict[str, Any]:
    """The built-in server plus this user's own servers. Other users' servers are never listed."""
    mine = (await db.execute(select(McpServer).where(McpServer.owner_id == user.id).order_by(McpServer.name))).scalars()
    return {
        "servers": [{"id": BUILTIN, "name": "DevPilot built-in", "url": "", "kind": "builtin"}]
        + [_server_row(s) for s in mine],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def connect_server(body: ServerIn, user: Developer, db: DB) -> dict[str, Any]:
    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The URL must start with http:// or https://.")
    host = body.url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    try:
        assert_public_host(host)
    except UrlRejected as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    row = McpServer(owner_id=user.id, name=body.name.strip(), url=body.url.strip())
    db.add(row)
    await db.commit()
    return _server_row(row)


@router.delete("/{server_id}")
async def remove_server(server_id: str, user: Developer, db: DB) -> dict[str, Any]:
    row = await _owned_server(db, user.id, server_id)
    await db.delete(row)
    await db.commit()
    return {"removed": server_id}


@router.get("/{server_id}/tools")
async def server_tools(server_id: str, user: Viewer, db: DB) -> dict[str, Any]:
    """Tools (with input schemas) and resources. A server that does not expose resources says so."""
    if server_id == BUILTIN:
        tools = await _builtin_tools(db, user)
        return {"tools": tools, "resources": [], "resources_supported": False}
    row = await _owned_server(db, user.id, server_id)

    async def action(session: Any) -> dict[str, Any]:
        listed = await session.list_tools()
        tools = [
            {"name": t.name, "description": t.description or "", "input_schema": _to_jsonable(t.inputSchema)}
            for t in listed.tools
        ]
        try:
            res = await session.list_resources()
            resources = [{"uri": str(r.uri), "name": r.name, "mime_type": r.mimeType or ""} for r in res.resources]
            supported = True
        except Exception:  # the server does not implement resources
            resources, supported = [], False
        return {"tools": tools, "resources": resources, "resources_supported": supported}

    return await _with_user_server(row.url, action)


def _clip(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return redact(text)[:OUTPUT_LIMIT]


async def _log_call(db: DB, user: Any, server: str, tool: str, args: dict[str, Any], out: dict[str, Any]) -> None:
    db.add(
        AuditLog(
            user_id=user.id,
            email=user.email,
            action="mcp.call_log",
            resource=f"{server}:{tool}",
            outcome="ok" if out["ok"] else "error",
            detail={
                "server": server,
                "tool": tool,
                "input": _clip(args),
                "output": _clip(out["output"]) if out["output"] is not None else "",
                "error": redact(out["error"])[:500],
                "latency_ms": out["latency_ms"],
            },
        )
    )


@router.post("/{server_id}/call")
async def call_tool(server_id: str, body: CallIn, user: Developer, db: DB) -> dict[str, Any]:
    started = time.monotonic()
    if server_id == BUILTIN:
        if body.tool not in READ_ONLY_TOOLS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only read-only built-in tools can be called here.")
        if not body.repo:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Built-in tools need a repo.")
        await assert_repo_access(db, user, body.repo)
        box = await _toolbox(db, user)
        res = await box.call(body.tool, {**body.arguments, "repo": body.repo})
        out = {
            "ok": res.ok,
            "output": res.data,
            "error": res.error,
            "latency_ms": res.duration_ms,
        }
    else:
        row = await _owned_server(db, user.id, server_id)

        async def action(session: Any) -> dict[str, Any]:
            res = await session.call_tool(body.tool, body.arguments)
            text = "\n".join(getattr(c, "text", "") for c in res.content)
            return {"ok": not res.isError, "output": text, "error": text if res.isError else ""}

        result = await _with_user_server(row.url, action)
        out = {**result, "latency_ms": int((time.monotonic() - started) * 1000)}
    await _log_call(db, user, server_id, body.tool, body.arguments, out)
    await db.commit()
    return {"ok": out["ok"], "output": out["output"], "error": redact(out["error"]), "latency_ms": out["latency_ms"]}


@router.get("/calls/log")
async def call_log(user: Viewer, db: DB, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    q = select(AuditLog).where(AuditLog.action == "mcp.call_log").order_by(AuditLog.at.desc()).limit(limit)
    if user.role != "ADMIN":
        q = q.where(AuditLog.user_id == user.id)
    rows = (await db.execute(q)).scalars().all()
    return {
        "calls": [
            {
                "at": r.at.isoformat(),
                "user": r.email,
                "server": r.detail.get("server", ""),
                "tool": r.detail.get("tool", ""),
                "ok": r.outcome == "ok",
                "input": r.detail.get("input", ""),
                "output": r.detail.get("output", ""),
                "error": r.detail.get("error", ""),
                "latency_ms": r.detail.get("latency_ms", 0),
            }
            for r in rows
        ]
    }
