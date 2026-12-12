"""Settings and conversation-history routes.

Owner-scoped: any signed-in user (VIEWER and up) for their own preferences, history and data.
ADMIN-only: database backups and restore. User role management reuses /admin/users (see api/auth.py).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api.deps import DB, Admin, SettingsDep, Viewer
from backend.core.config import Settings
from backend.core.errors import ValidationFailed
from backend.repositories.users import audit
from backend.services import settings_history as svc

router = APIRouter(tags=["settings-history"])


class PreferencesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["system", "light", "dark"] | None = None
    density: Literal["comfortable", "compact"] | None = None


class GithubTokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=300)


class HistoryPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    pinned: bool | None = None


class DeleteDataIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal["DELETE"]


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=64)
    confirm: str = Field(max_length=16)


def _day(value: str | None, *, end: bool) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as e:
        raise ValidationFailed("dates must be YYYY-MM-DD") from e
    return d + timedelta(days=1) if end else d


def _settings_out(settings: Settings, row: Any) -> dict[str, Any]:
    return {
        "theme": row.theme if row else "system",
        "density": row.density if row else "comfortable",
        "github_token": svc.github_token_status(row),
        "providers": svc.provider_status(settings),
    }


@router.get("/settings/me")
async def my_settings(user: Viewer, db: DB, settings: SettingsDep) -> dict[str, Any]:
    return _settings_out(settings, await svc.get_or_create_settings(db, user))


@router.put("/settings/preferences")
async def put_preferences(body: PreferencesIn, user: Viewer, db: DB, settings: SettingsDep) -> dict[str, Any]:
    row = await svc.update_preferences(db, user, theme=body.theme, density=body.density)
    return _settings_out(settings, row)


@router.put("/settings/github-token")
async def put_github_token(body: GithubTokenIn, user: Viewer, db: DB, settings: SettingsDep) -> dict[str, Any]:
    status = await svc.set_github_token(settings, db, user, body.token)
    await audit(db, action="settings.github_token_set", user=user)
    return {"github_token": status}


@router.delete("/settings/github-token")
async def delete_github_token(user: Viewer, db: DB) -> dict[str, Any]:
    status = await svc.clear_github_token(db, user)
    await audit(db, action="settings.github_token_clear", user=user)
    return {"github_token": status}


@router.post("/settings/providers/{provider}/test")
async def test_provider(provider: str, user: Viewer, settings: SettingsDep) -> dict[str, Any]:
    return await svc.test_provider(settings, provider)


@router.get("/settings/data/export")
async def export_my_data(user: Viewer, db: DB) -> Response:
    data = await svc.export_all_data(db, user)
    await audit(db, action="data.export", user=user)
    return Response(
        content=svc.redact_json(data),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="devpilot-data.json"'},
    )


@router.delete("/settings/data")
async def delete_my_data(body: DeleteDataIn, user: Viewer, db: DB) -> dict[str, Any]:
    counts = await svc.delete_all_user_data(db, user)
    await audit(db, action="data.delete_all", user=user, detail=counts)
    return {"deleted": counts}


@router.get("/history")
async def list_history(
    user: Viewer,
    db: DB,
    q: str = "",
    repo: str = "",
    since: str | None = None,
    until: str | None = None,
    grouped: bool = False,
) -> Any:
    items = await svc.list_history(
        db, user, q=q[:200], repo=repo[:300], since=_day(since, end=False), until=_day(until, end=True)
    )
    return svc.group_by_repo_and_date(items) if grouped else items


@router.get("/history/repos")
async def history_repos(user: Viewer, db: DB) -> list[str]:
    items = await svc.list_history(db, user, limit=500)
    return sorted({i["repo_full_name"] for i in items if i["repo_full_name"]})


@router.get("/history/{conv_id}")
async def get_history(conv_id: str, user: Viewer, db: DB) -> dict[str, Any]:
    return await svc.conversation_detail(db, user, conv_id)


@router.patch("/history/{conv_id}")
async def patch_history(conv_id: str, body: HistoryPatchIn, user: Viewer, db: DB) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if body.title is not None:
        out = await svc.rename_conversation(db, user, conv_id, body.title)
    if body.pinned is not None:
        out = await svc.set_pinned(db, user, conv_id, body.pinned)
    if not out:
        out = svc.conversation_out(await svc.owned_conversation(db, user, conv_id))
    return out


@router.delete("/history/{conv_id}", status_code=204)
async def remove_history(conv_id: str, user: Viewer, db: DB) -> None:
    await svc.delete_conversation(db, user, conv_id)
    await audit(db, action="history.delete", user=user, resource=conv_id)


@router.get("/history/{conv_id}/export")
async def export_history(conv_id: str, user: Viewer, db: DB, format: str = "md") -> Response:
    body, filename = await svc.export_conversation(db, user, conv_id, format)
    media = "text/markdown; charset=utf-8" if format == "md" else "application/json"
    await audit(db, action="history.export", user=user, resource=conv_id, detail={"format": format})
    return Response(
        content=body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.get("/admin/backups")
async def backup_status(_: Admin, settings: SettingsDep) -> dict[str, Any]:
    return svc.backup_status(settings)


@router.post("/admin/backups", status_code=201)
async def create_backup(admin: Admin, db: DB, settings: SettingsDep) -> dict[str, Any]:
    entry = await svc.create_backup(settings)
    await audit(db, action="backup.create", user=admin, resource=entry["name"])
    return entry


@router.post("/admin/backups/restore")
async def restore_backup(body: RestoreIn, admin: Admin, db: DB, settings: SettingsDep) -> dict[str, Any]:
    out = await svc.restore_backup(settings, body.name, body.confirm)
    await audit(db, action="backup.restore", user=admin, resource=body.name, detail=out)
    return out
