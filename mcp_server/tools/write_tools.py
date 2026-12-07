"""Write tools. Registered ONLY when ENABLE_WRITE_TOOLS=true; every call needs an approved, parameter-bound approval."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field
from sqlalchemy import select

from backend.core.roles import Role
from backend.database.base import utcnow
from backend.database.session import session_scope
from backend.models.tables import Approval
from backend.services.container import get_container
from mcp_server.guard import get_caller, guarded
from mcp_server.schemas import models as m
from mcp_server.tools.engineering_tools import params_hash
from mcp_server.tools.github_tools import Repo


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        description="WRITE: post a comment on an issue/PR. Requires an approval_id that the user approved for exactly these parameters."
    )
    @guarded("post_issue_comment", min_role=Role.DEVELOPER)
    async def post_issue_comment(
        repo: Repo,
        number: Annotated[int, Field(ge=1)],
        body: Annotated[str, Field(min_length=1, max_length=4000)],
        approval_id: str,
    ) -> m.WriteResult:
        caller = get_caller()
        params = {"number": number, "body": body}
        async with session_scope() as db:
            a = (await db.execute(select(Approval).where(Approval.id == approval_id))).scalar_one_or_none()
            if (
                a is None
                or a.status != "approved"
                or a.repo_full_name != repo
                or a.action != "post_issue_comment"
                or a.params_hash != params_hash(params)
                or a.user_id != caller.user_id
            ):
                raise ToolError("forbidden: no matching approved approval for these exact parameters")
            a.status, a.decided_at = "executed", utcnow()
        url = await get_container().github.post_issue_comment(repo, number, body)
        return m.WriteResult(ok=True, url=url, message="comment posted")
