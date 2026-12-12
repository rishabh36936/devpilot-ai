"""The ONLY way the frontend talks to the backend. No business logic here; just typed HTTP calls.

The frontend holds no backend secrets: it forwards the user's OIDC ID token (or dev token) as a Bearer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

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

    def request_bytes(self, method: str, path: str, *, params: dict | None = None) -> bytes:
        """Raw body for file downloads (exports)."""
        try:
            r = httpx.request(
                method,
                f"{self.base_url}/api/v1{path}",
                headers=self._headers(),
                params={k: v for k, v in (params or {}).items() if v is not None},
                timeout=self._timeout,
            )
        except httpx.HTTPError as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e
        self._raise(r)
        return r.content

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
            r = httpx.get(f"{self.base_url}/healthz", timeout=10)
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e

    def dev_login(self, email: str, role: str) -> dict:
        return self.request("POST", "/auth/dev-login", json_body={"email": email, "role": role})

    def admin_login(self, username: str, password: str) -> dict:
        return self.request("POST", "/auth/admin-login", json_body={"username": username, "password": password})

    def otp_request(self, email: str) -> dict:
        return self.request("POST", "/auth/otp/request", json_body={"email": email})

    def otp_verify(self, email: str, code: str) -> dict:
        return self.request("POST", "/auth/otp/verify", json_body={"email": email, "code": code})

    # -- identity / admin ------------------------------------------------------------
    def me(self) -> dict:
        return self.request("GET", "/me")

    def list_users(self) -> list[dict]:
        return self.request("GET", "/admin/users")

    def set_role(self, user_id: str, role: str) -> dict:
        return self.request("PUT", f"/admin/users/{user_id}/role", json_body={"role": role})

    def audit_log(self, limit: int = 200) -> list[dict]:
        return self.request("GET", "/admin/audit", params={"limit": limit})

    # -- repositories ----------------------------------------------------------------
    def list_repos(self) -> list[dict]:
        return self.request("GET", "/repos")

    def github_repos(self) -> list[dict]:
        return self.request("GET", "/repos/github", timeout=60)

    def connect_repo(self, full_name: str) -> dict:
        return self.request("POST", "/repos/connect", json_body={"full_name": full_name}, timeout=60)

    def metadata(self, repo: str) -> dict:
        return self.request("GET", f"/repos/{repo}/metadata", timeout=60)

    def branches(self, repo: str) -> list[dict]:
        return self.request("GET", f"/repos/{repo}/branches")

    def tree(self, repo: str, ref: str, path: str = "") -> dict:
        return self.request("GET", f"/repos/{repo}/tree", params={"ref": ref, "path": path}, timeout=60)

    def read_file(self, repo: str, path: str, ref: str) -> dict:
        return self.request("GET", f"/repos/{repo}/file", params={"path": path, "ref": ref})

    def start_index(self, repo: str, branch: str, mode: str = "incremental") -> dict:
        return self.request("POST", f"/repos/{repo}/index", json_body={"branch": branch, "mode": mode})

    def index_status(self, repo: str, branch: str) -> dict:
        return self.request("GET", f"/repos/{repo}/index-status", params={"branch": branch})

    def index_runs(self, repo: str) -> list[dict]:
        return self.request("GET", f"/repos/{repo}/index-runs")

    def indexed_files(self, repo: str, branch: str) -> list[dict]:
        return self.request("GET", f"/repos/{repo}/indexed-files", params={"branch": branch})

    def explorer_overview(self, repo: str, branch: str) -> dict:
        return self.request("GET", f"/repos/{repo}/explorer/overview", params={"branch": branch}, timeout=60)

    def explorer_graph(self, repo: str, branch: str, max_files: int = 300) -> dict:
        return self.request(
            "GET", f"/repos/{repo}/explorer/graph", params={"branch": branch, "max_files": max_files}, timeout=120
        )

    def explorer_hotspots(self, repo: str, branch: str, sample: int = 30) -> dict:
        return self.request(
            "GET", f"/repos/{repo}/explorer/hotspots", params={"branch": branch, "sample": sample}, timeout=120
        )

    def explorer_contributors(self, repo: str) -> dict:
        return self.request("GET", f"/repos/{repo}/explorer/contributors", timeout=60)

    def explorer_signals(self, repo: str) -> dict:
        return self.request("GET", f"/repos/{repo}/explorer/signals", timeout=60)

    def explorer_impact(self, repo: str, branch: str, path: str) -> dict:
        return self.request(
            "GET", f"/repos/{repo}/explorer/impact", params={"branch": branch, "path": path}, timeout=120
        )

    def explorer_ask(self, repo: str, path: str, branch: str, question: str = "") -> dict:
        body = {"path": path, "branch": branch, "question": question}
        return self.request("POST", f"/repos/{repo}/explorer/ask", json_body=body, timeout=180)

    def graph(
        self, repo: str, branch: str, *, level: str = "file", max_nodes: int = 150, include_tests: bool = True
    ) -> dict:
        return self.request(
            "GET",
            f"/repos/{repo}/graph",
            params={"branch": branch, "level": level, "max_nodes": max_nodes, "include_tests": include_tests},
            timeout=60,
        )

    def grant_access(self, repo: str, email: str) -> None:
        self.request("POST", f"/repos/{repo}/access", json_body={"email": email})

    def revoke_access(self, repo: str, email: str) -> None:
        self.request("DELETE", f"/repos/{repo}/access", json_body={"email": email})

    # -- RAG ------------------------------------------------------------------------------
    def rag_search(self, repo: str, branch: str, query: str, mode: str, top_k: int = 6, rewrite: bool = False) -> dict:
        return self.request(
            "POST",
            "/rag/search",
            json_body={
                "repo": repo,
                "branch": branch,
                "query": query,
                "mode": mode,
                "top_k": top_k,
                "rewrite": rewrite,
            },
            timeout=90,
        )

    def rag_stats(self) -> dict:
        return self.request("GET", "/rag/stats")

    # -- document knowledge base (uploads, library, grounded ask) ---------------------------
    def kb_stats(self) -> dict:
        return self.request("GET", "/kb/stats")

    def kb_documents(self) -> list[dict]:
        return self.request("GET", "/kb/documents")["documents"]

    def kb_upload(self, name: str, data: bytes) -> dict:
        try:
            r = httpx.post(
                f"{self.base_url}/api/v1/kb/documents",
                headers=self._headers(),
                files={"file": (name, data)},
                timeout=max(self._timeout, 120.0),
            )
        except httpx.HTTPError as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e
        self._raise(r)
        return r.json()

    def kb_delete(self, name: str) -> dict:
        return self.request("DELETE", f"/kb/documents/{quote(name, safe='')}")

    def kb_ask(self, question: str) -> Iterator[StreamItem]:
        return self.stream("/kb/ask", {"question": question})

    # -- settings: preferences, GitHub token, providers, own data ---------------------------
    def settings_me(self) -> dict:
        return self.request("GET", "/settings/me")

    def put_preferences(self, theme: str | None = None, density: str | None = None) -> dict:
        body = {k: v for k, v in {"theme": theme, "density": density}.items() if v is not None}
        return self.request("PUT", "/settings/preferences", json_body=body)

    def put_github_token(self, token: str) -> dict:
        return self.request("PUT", "/settings/github-token", json_body={"token": token}, timeout=30)

    def delete_github_token(self) -> dict:
        return self.request("DELETE", "/settings/github-token")

    def test_provider(self, provider: str) -> dict:
        return self.request("POST", f"/settings/providers/{provider}/test", timeout=20)

    def export_my_data(self) -> bytes:
        return self.request_bytes("GET", "/settings/data/export")

    def delete_my_data(self) -> dict:
        return self.request("DELETE", "/settings/data", json_body={"confirm": "DELETE"})

    # -- conversation history (owner-scoped) ------------------------------------------------
    def history(self, q: str = "", repo: str = "", since: str = "", until: str = "", grouped: bool = False) -> list:
        params = {"q": q, "repo": repo, "since": since or None, "until": until or None, "grouped": grouped}
        return self.request("GET", "/history", params=params)

    def history_repos(self) -> list[str]:
        return self.request("GET", "/history/repos")

    def history_detail(self, cid: str) -> dict:
        return self.request("GET", f"/history/{cid}")

    def history_patch(self, cid: str, title: str | None = None, pinned: bool | None = None) -> dict:
        body = {k: v for k, v in {"title": title, "pinned": pinned}.items() if v is not None}
        return self.request("PATCH", f"/history/{cid}", json_body=body)

    def history_delete(self, cid: str) -> None:
        self.request("DELETE", f"/history/{cid}")

    def history_export(self, cid: str, fmt: str) -> bytes:
        return self.request_bytes("GET", f"/history/{cid}/export", params={"format": fmt})

    # -- backups (ADMIN) ----------------------------------------------------------------------
    def backup_status(self) -> dict:
        return self.request("GET", "/admin/backups")

    def create_backup(self) -> dict:
        return self.request("POST", "/admin/backups", timeout=120)

    def restore_backup(self, name: str) -> dict:
        return self.request(
            "POST", "/admin/backups/restore", json_body={"name": name, "confirm": "RESTORE"}, timeout=120
        )

    # -- overview / ops -------------------------------------------------------------------
    def overview(self) -> dict:
        return self.request("GET", "/overview")

    def usage_summary(self, days: int = 14, scope: str = "me") -> dict:
        return self.request("GET", "/usage/summary", params={"days": days, "scope": scope})

    def mcp_health(self) -> dict:
        return self.request("GET", "/mcp/health")

    def mcp_tools(self) -> list[dict]:
        return self.request("GET", "/mcp/tools", timeout=60)

    def mcp_call(self, repo: str, tool: str, arguments: dict) -> dict:
        return self.request(
            "POST", "/mcp/call", json_body={"repo": repo, "tool": tool, "arguments": arguments}, timeout=120
        )

    # -- per-user knowledge base (/kb/me) ------------------------------------------------
    def my_documents(self) -> list[dict]:
        return self.request("GET", "/kb/me/documents")["documents"]

    def my_document_upload(self, name: str, data: bytes) -> dict:
        try:
            r = httpx.post(
                f"{self.base_url}/api/v1/kb/me/documents",
                headers=self._headers(),
                files={"file": (name, data)},
                timeout=max(self._timeout, 120.0),
            )
        except httpx.HTTPError as e:
            raise ApiError(0, "unreachable", f"{type(e).__name__}: {e}") from e
        self._raise(r)
        return r.json()

    def my_document_url(self, url: str) -> dict:
        return self.request("POST", "/kb/me/documents/url", json_body={"url": url}, timeout=120)

    def my_document_retry(self, doc_id: str) -> dict:
        return self.request("POST", f"/kb/me/documents/{doc_id}/retry", timeout=120)

    def my_document_delete(self, doc_id: str) -> dict:
        return self.request("DELETE", f"/kb/me/documents/{doc_id}")

    def my_search(self, query: str, k: int = 6) -> dict:
        return self.request("POST", "/kb/me/search", json_body={"query": query, "k": k}, timeout=120)

    # -- MCP servers and usage dashboard ---------------------------------------------------
    def mcp_servers(self) -> list[dict]:
        return self.request("GET", "/mcp/servers")["servers"]

    def mcp_connect(self, name: str, url: str) -> dict:
        return self.request("POST", "/mcp/servers", json_body={"name": name, "url": url}, timeout=60)

    def mcp_remove(self, server_id: str) -> dict:
        return self.request("DELETE", f"/mcp/servers/{server_id}")

    def mcp_server_tools(self, server_id: str) -> dict:
        return self.request("GET", f"/mcp/servers/{server_id}/tools", timeout=60)

    def mcp_server_call(self, server_id: str, tool: str, arguments: dict, repo: str = "") -> dict:
        return self.request(
            "POST",
            f"/mcp/servers/{server_id}/call",
            json_body={"tool": tool, "arguments": arguments, "repo": repo},
            timeout=120,
        )

    def mcp_call_log(self, limit: int = 50) -> list[dict]:
        return self.request("GET", "/mcp/servers/calls/log", params={"limit": limit})["calls"]

    def usage_dashboard(self, days: int = 14, scope: str = "me") -> dict:
        return self.request("GET", "/usage/dashboard", params={"days": days, "scope": scope})

    # -- conversations / memory -------------------------------------------------------------
    def conversations(self) -> list[dict]:
        return self.request("GET", "/chat/conversations")

    def conversation(self, cid: str) -> dict:
        return self.request("GET", f"/chat/conversations/{cid}")

    def rename_conversation(self, cid: str, title: str) -> dict:
        return self.request("PATCH", f"/chat/conversations/{cid}", json_body={"title": title})

    def delete_conversation(self, cid: str) -> None:
        self.request("DELETE", f"/chat/conversations/{cid}")

    def delete_all_conversations(self) -> None:
        self.request("DELETE", "/chat/conversations")

    def memories(self, repo: str = "", kind: str = "") -> list[dict]:
        return self.request("GET", "/memory", params={"repo": repo, "kind": kind})

    def add_preference(self, title: str, content: str, repo: str = "") -> dict:
        return self.request("POST", "/memory", json_body={"title": title, "content": content, "repo": repo})

    def delete_memory(self, mid: str) -> None:
        self.request("DELETE", f"/memory/{mid}")

    def delete_all_memory(self) -> None:
        self.request("DELETE", "/memory")

    def chat_stream(self, body: dict) -> Iterator[StreamItem]:
        return self.stream("/chat/stream", body)

    # -- approvals ------------------------------------------------------------------------
    def approvals(self) -> list[dict]:
        return self.request("GET", "/approvals")

    def approve(self, aid: str) -> dict:
        return self.request("POST", f"/approvals/{aid}/approve")

    def reject(self, aid: str) -> dict:
        return self.request("POST", f"/approvals/{aid}/reject")

    def execute_approval(self, aid: str) -> dict:
        return self.request("POST", f"/approvals/{aid}/execute", timeout=60)

    # -- CI/CD ----------------------------------------------------------------------------
    def ci_runs(self, repo: str, branch: str = "", status: str = "", limit: int = 30) -> list[dict]:
        return self.request(
            "GET", f"/ci/{repo}/runs", params={"branch": branch, "status": status, "limit": limit}, timeout=60
        )

    def ci_run(self, repo: str, run_id: int) -> dict:
        return self.request("GET", f"/ci/{repo}/runs/{run_id}", timeout=60)

    def incidents(self, repo: str) -> list[dict]:
        return self.request("GET", f"/ci/{repo}/incidents")

    def admin_runs(self) -> list[dict]:
        return self.request("GET", "/admin/runs")
