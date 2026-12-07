"""The ONLY way the frontend talks to the backend. No business logic here; just typed HTTP calls.

The frontend holds no backend secrets: it forwards the user's OIDC ID token (or dev token) as a Bearer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, trace_id: str = "", detail: dict | None = None):
        super().__init__(message)
        self.status, self.error, self.message, self.trace_id, self.detail = (
            status,
            error,
            message,
            trace_id,
            detail or {},
        )

    @property
    def is_auth(self) -> bool:
        return self.status == 401

    @property
    def is_forbidden(self) -> bool:
        return self.status == 403

    def user_message(self) -> str:
        tid = f" (trace {self.trace_id})" if self.trace_id else ""
        if self.status == 401:
            return "Your session is not valid. Please sign in again."
        if self.status == 403:
            return f"You do not have permission for this action: {self.message}"
        if self.status == 429:
            return f"Rate limited. {self.message}{tid}"
        if self.status == 0:
            return f"Cannot reach the backend: {self.message}"
        return f"{self.message}{tid}"


@dataclass
class StreamItem:
    event: str
    data: dict[str, Any] = field(default_factory=dict)


def backend_url() -> str:
    url = os.environ.get("BACKEND_URL", "")
    if not url:
        try:
            import streamlit as st

            url = str(st.secrets.get("BACKEND_URL", ""))
        except Exception:
            url = ""
    return (url or "http://localhost:8000").rstrip("/")


class ApiClient:
    def __init__(self, base_url: str, token_provider: Callable[[], str | None], timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token_provider
        self._timeout = timeout

    # -- plumbing -------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        t = self._token()
        return {"Authorization": f"Bearer {t}"} if t else {}

    def _raise(self, r: httpx.Response) -> None:
        if r.status_code < 400:
            return
        try:
            b = r.json()
        except ValueError:
            b = {}
        raise ApiError(
            r.status_code,
            b.get("error", "error"),
            b.get("message", r.text[:200] or "request failed"),
            b.get("trace_id", ""),
            b.get("detail"),
        )

    def request(
        self, method: str, path: str, *, json_body: Any = None, params: dict | None = None, timeout: float | None = None
    ) -> Any:
        try:
            r = httpx.request(
                method,
                f"{self.base_url}/api/v1{path}",
                headers=self._headers(),
                json=json_body,
                params={k: v for k, v in (params or {}).items() if v is not None},
                timeout=timeout or self._timeout,
            )
        except httpx.HTTPError as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e
        self._raise(r)
        return r.json() if r.content else None

    def stream(self, path: str, body: dict, timeout: float = 300.0) -> Iterator[StreamItem]:
        """Consume a server-sent-events endpoint."""
        try:
            with httpx.stream(
                "POST",
                f"{self.base_url}/api/v1{path}",
                headers=self._headers(),
                json=body,
                timeout=httpx.Timeout(timeout, connect=10.0),
            ) as r:
                if r.status_code >= 400:
                    r.read()
                    self._raise(r)
                ev = "message"
                for line in r.iter_lines():
                    if line.startswith("event:"):
                        ev = line[6:].strip()
                    elif line.startswith("data:"):
                        try:
                            yield StreamItem(ev, json.loads(line[5:].strip()))
                        except ValueError:
                            continue
                    elif not line:
                        ev = "message"
        except httpx.HTTPError as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e

    # -- unauthenticated -------------------------------------------------------
    def health(self) -> dict:
        try:
            r = httpx.get(f"{self.base_url}/health", timeout=10)
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e

    def dev_login(self, email: str, role: str) -> dict:
        return self.request("POST", "/auth/dev-login", json_body={"email": email, "role": role})

    # -- identity / admin ------------------------------------------------------------
    def me(self) -> dict:
        return self.request("GET", "/me")

    def list_users(self) -> list[dict]:
        return self.request("GET", "/admin/users")

    def set_role(self, user_id: str, role: str) -> dict:
        return self.request("PUT", f"/admin/users/{user_id}/role", json_body={"role": role})

    def audit_log(self, limit: int = 200) -> list[dict]:
        return self.request("GET", "/admin/audit", params={"limit": limit})
