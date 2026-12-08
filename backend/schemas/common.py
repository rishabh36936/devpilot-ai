from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RoleName = Literal["ADMIN", "DEVELOPER", "VIEWER"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(ORM):
    id: str
    email: str
    name: str
    role: RoleName
    is_active: bool


class RoleUpdate(BaseModel):
    role: RoleName


class DevLoginIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    role: RoleName = "DEVELOPER"
    name: str = Field(default="", max_length=200)


class DevLoginOut(BaseModel):
    access_token: str
    user: UserOut


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    env: str
    auth_mode: str
    checks: dict[str, str]


class ErrorOut(BaseModel):
    error: str
    message: str
    trace_id: str = ""
    detail: dict = Field(default_factory=dict)


class AuditOut(ORM):
    id: int
    at: datetime
    email: str
    action: str
    resource: str
    outcome: str
    trace_id: str


_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class OtpRequestIn(BaseModel):
    email: str = Field(pattern=_EMAIL, max_length=320)


class OtpRequestOut(BaseModel):
    status: str = "sent"
    message: str = "If this address is allowed, a sign-in code has been emailed to it."
    resend_after_s: int = 60


class OtpVerifyIn(BaseModel):
    email: str = Field(pattern=_EMAIL, max_length=320)
    code: str = Field(pattern=r"^\d{6}$")


class AdminLoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)
