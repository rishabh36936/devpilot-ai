"""Per-call authorisation, validation, timeout, audit and output sanitising for every MCP tool.

Identity comes ONLY from the signed X-DevPilot-Context header minted by the backend (no secrets inside).
A tool call without a valid token, with insufficient role, or for a repo outside the caller's grants is refused.
"""

from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from pydantic import BaseModel

from backend.core.config import get_settings
from backend.core.errors import DevPilotError
from backend.core.roles import Role
from backend.core.safety import parse_repo_full_name
from backend.core.secrets_scan import injection_signals, redact
from backend.core.tokens import verify_context_token
from backend.observability.logging import get_logger, trace_id_var

log = get_logger("mcp")
CTX_HEADER = "x-devpilot-context"
R = TypeVar("R", bound=BaseModel)

# Server-side allowlist: only these tool names may ever be served (defence in depth against rogue registration).
ALLOWED_TOOLS: set[str] = {
    "list_repositories",
    "get_repository_metadata",
    "get_branches",
    "get_directory_tree",
    "read_file",
    "search_code",
    "get_commit_history",
    "get_pull_requests",
    "get_pull_request_details",
    "get_workflow_runs",
    "get_workflow_run_logs",
    "get_issues",
    "search_indexed_repository",
    "retrieve_code_context",
    "analyse_stack_trace",
    "search_documentation",
    "retrieve_similar_incidents",
    "get_test_coverage_report",
    "request_approval",
    "post_issue_comment",
}


@dataclass
class Caller:
    user_id: str
    email: str
    role: Role
    repos: set[str]
    trace_id: str


def get_caller() -> Caller:
    tok = get_http_headers(include_all=True).get(CTX_HEADER, "")
    if not tok:
        raise ToolError("unauthenticated: missing MCP context token")
    try:
        c = verify_context_token(tok, get_settings())
    except DevPilotError as e:
        raise ToolError("unauthenticated: invalid or expired MCP context token") from e
    return Caller(c["sub"], c.get("email", ""), Role(c["role"]), set(c.get("repos", [])), c.get("trace", ""))


def sanitize(value: Any) -> Any:
    """Redact secrets in every string of a tool result."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    return value


def _flag_injection(result: BaseModel) -> None:
    if not hasattr(result, "injection_signals"):
        return
    blob = result.model_dump_json()
    result.injection_signals = injection_signals(blob)[:5]  # type: ignore[attr-defined]


async def _record(caller: Caller | None, tool: str, args: dict[str, Any], ok: bool, ms: int, err: str) -> None:
    try:
        from backend.database.session import session_scope
        from backend.models.tables import ToolCall

        async with session_scope() as db:
            db.add(
                ToolCall(
                    user_id=caller.user_id if caller else "",
                    trace_id=caller.trace_id if caller else "",
                    agent="mcp",
                    tool=tool,
                    args=sanitize({k: (v if len(str(v)) < 300 else str(v)[:300] + "…") for k, v in args.items()}),
                    ok=ok,
                    duration_ms=ms,
                    error=err[:500],
                )
            )
    except Exception as e:  # auditing must never take a tool down, but it must be visible
        log.warning("tool_audit_failed", tool=tool, error=type(e).__name__)


def guarded(
    name: str,
    *,
    min_role: Role = Role.VIEWER,
    repo_arg: str | None = "repo",
    timeout_s: float = 45.0,
) -> Callable[[Callable[..., Awaitable[R]]], Callable[..., Awaitable[R]]]:
    """Decorator: auth -> role -> repo ACL -> validation -> timeout -> audit -> sanitise."""
    if name not in ALLOWED_TOOLS:
        raise RuntimeError(f"tool {name!r} is not in the MCP allowlist")

    def deco(fn: Callable[..., Awaitable[R]]) -> Callable[..., Awaitable[R]]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> R:
            t0 = time.monotonic()
            caller: Caller | None = None
            try:
                caller = get_caller()
                trace_id_var.set(caller.trace_id or "-")
                from backend.observability.context import current_user_id

                current_user_id.set(caller.user_id)  # LLM usage inside tools (query rewrite) is attributed to the caller
                if not caller.role.at_least(min_role):
                    raise ToolError(f"forbidden: tool '{name}' requires role {min_role.value}")
                if repo_arg:
                    repo = kwargs.get(repo_arg)
                    if repo is None:
                        raise ToolError(f"invalid input: '{repo_arg}' is required")
                    try:
                        parse_repo_full_name(repo)
                    except DevPilotError as e:
                        raise ToolError(f"invalid input: {e.message}") from e
                    if repo not in caller.repos:
                        raise ToolError(f"forbidden: no access to repository '{repo}'")
                result = await asyncio.wait_for(fn(*args, **kwargs), timeout=timeout_s)
                result = type(result).model_validate(sanitize(result.model_dump()))
                _flag_injection(result)
                ms = int((time.monotonic() - t0) * 1000)
                log.info("tool_ok", tool=name, user=caller.user_id, ms=ms)
                await _record(caller, name, kwargs, True, ms, "")
                return result
            except ToolError as e:
                ms = int((time.monotonic() - t0) * 1000)
                log.warning("tool_refused", tool=name, error=str(e)[:200])
                await _record(caller, name, kwargs, False, ms, str(e))
                raise
            except TimeoutError as e:
                await _record(caller, name, kwargs, False, int(timeout_s * 1000), "timeout")
                raise ToolError(f"timeout: '{name}' exceeded {timeout_s:.0f}s") from e
            except DevPilotError as e:
                await _record(caller, name, kwargs, False, int((time.monotonic() - t0) * 1000), e.code)
                raise ToolError(f"{e.code}: {redact(e.message)}") from e
            except Exception as e:
                log.error("tool_crashed", tool=name, error=f"{type(e).__name__}: {str(e)[:200]}")
                await _record(caller, name, kwargs, False, int((time.monotonic() - t0) * 1000), type(e).__name__)
                raise ToolError(f"internal_error: tool '{name}' failed ({type(e).__name__})") from e

        return wrapper

    return deco
