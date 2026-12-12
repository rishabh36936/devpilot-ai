"""Async GitHub REST client (read-only). Auth: fine-grained PAT now, GitHub App installation token later.

The token is attached ONLY as an Authorization header from backend env; it never appears in URLs, logs,
exceptions, or return values.
"""

from __future__ import annotations

import asyncio
import base64
import random
import time
from typing import Any

import httpx

from backend.core.config import Settings
from backend.core.errors import GitHubError, GitHubRateLimited, NotFound
from backend.core.safety import parse_repo_full_name, safe_repo_path, validate_ref
from backend.observability.logging import get_logger

log = get_logger("github")


CACHE_TTL_S = 600.0


class GitHubClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None, *, max_retries: int = 3) -> None:
        self.s = settings
        self.max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=settings.github_api_url,
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=False,
        )
        self._cache: dict[Any, tuple[float, httpx.Response]] = {}
        self.rate_remaining: int | None = None
        self.rate_reset: int | None = None
        self._token_rejected = False  # set when GitHub answers 401 to a configured token

    # -- core -------------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        tok = self.s.github_token.get_secret_value()
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "devpilot-ai",
        }
        # Optional: public repositories work unauthenticated (60 requests/hour); a token raises the limit.
        # Once GitHub has rejected the configured token, requests go anonymous (see _request_uncached).
        if tok and not self._token_rejected:
            headers["Authorization"] = f"Bearer {tok}"
        return headers

    async def _request(
        self, method: str, path: str, *, params: dict[str, Any] | None = None, raw: bool = False
    ) -> httpx.Response:
        """GET responses are cached briefly (unauthenticated GitHub allows only 60 calls/hour, and the UI re-reads
        branches/metadata on every click). When rate-limited, a stale cached copy is served instead of failing."""
        if method != "GET" or raw:
            return await self._request_uncached(method, path, params=params, raw=raw)
        key = (path, tuple(sorted((params or {}).items())))
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL_S:
            return hit[1]
        try:
            r = await self._request_uncached(method, path, params=params, raw=raw)
        except GitHubRateLimited:
            if hit:
                return hit[1]
            raise
        if len(self._cache) > 500:
            self._cache.clear()
        self._cache[key] = (time.monotonic(), r)
        return r

    async def _request_uncached(
        self, method: str, path: str, *, params: dict[str, Any] | None = None, raw: bool = False
    ) -> httpx.Response:
        last_err = ""
        for attempt in range(self.max_retries):
            try:
                r = await self._client.request(method, path, params=params, headers=self._headers())
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_err = f"{type(e).__name__}"
                await asyncio.sleep(min(2**attempt, 8) + random.uniform(0, 0.3))  # noqa: S311
                continue
            rem, reset = r.headers.get("x-ratelimit-remaining"), r.headers.get("x-ratelimit-reset")
            if rem is not None:
                self.rate_remaining, self.rate_reset = int(rem), int(reset or 0)
            if r.status_code in (301, 302, 307) and raw:
                return r
            if r.status_code < 400:
                return r
            if r.status_code in (403, 429):
                body = r.text[:300].lower()
                if rem == "0" or "rate limit" in body or r.status_code == 429:
                    retry_after = r.headers.get("retry-after")
                    wait = float(retry_after) if retry_after else max(0.0, int(reset or 0) - time.time())
                    if wait <= 10 and attempt + 1 < self.max_retries:  # short secondary limit: wait it out
                        await asyncio.sleep(wait + 0.5)
                        continue
                    raise GitHubRateLimited(
                        "GitHub API rate limit reached",
                        detail={"retry_after_s": int(wait), "reset_epoch": int(reset or 0)},
                    )
                raise GitHubError(f"GitHub denied access (403): {_msg(r)}", detail={"status": 403})
            if r.status_code == 404:
                raise NotFound(
                    f"GitHub resource not found or not visible to the configured token: {path.split('?')[0]}"
                )
            if r.status_code == 401:
                if "Authorization" in self._headers() and not self._token_rejected:
                    # A bad token makes GitHub refuse even public repos. Drop it and retry anonymously.
                    self._token_rejected = True
                    log.warning("github_token_rejected_falling_back_to_anonymous")
                    continue
                raise GitHubError("GitHub token is invalid or expired (401)", detail={"status": 401})
            if r.status_code >= 500:
                last_err = f"HTTP {r.status_code}"
                await asyncio.sleep(min(2**attempt, 8) + random.uniform(0, 0.3))  # noqa: S311
                continue
            raise GitHubError(f"GitHub error {r.status_code}: {_msg(r)}", detail={"status": r.status_code})
        raise GitHubError(f"GitHub unavailable after retries ({last_err})")

    async def _json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return (await self._request("GET", path, params=params)).json()

    async def _paginate(
        self, path: str, params: dict[str, Any] | None = None, *, max_items: int = 300, key: str | None = None
    ) -> list[Any]:
        out: list[Any] = []
        page, per = 1, min(100, max_items)
        while len(out) < max_items:
            data = await self._json(path, {**(params or {}), "per_page": per, "page": page})
            items = data[key] if key else data
            out.extend(items)
            if len(items) < per:
                break
            page += 1
        return out[:max_items]

    # -- repos -------------------------------------------------------------------
    async def whoami(self) -> dict[str, Any]:
        u = await self._json("/user")
        return {"login": u["login"], "id": u["id"]}

    async def list_repositories(self, *, max_items: int = 200) -> list[dict[str, Any]]:
        repos = await self._paginate(
            "/user/repos",
            {"sort": "pushed", "affiliation": "owner,collaborator,organization_member"},
            max_items=max_items,
        )
        allow = self.s.allowed_owners
        return [_repo(r) for r in repos if not allow or r["owner"]["login"].lower() in allow]

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        self._check_owner(o)
        return _repo(await self._json(f"/repos/{o}/{n}"))

    def _check_owner(self, owner: str) -> None:
        allow = self.s.allowed_owners
        if allow and owner.lower() not in allow:
            raise NotFound("repository owner is not in ALLOWED_REPO_OWNERS")

    async def get_branches(self, full_name: str, *, max_items: int = 100) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        bs = await self._paginate(f"/repos/{o}/{n}/branches", max_items=max_items)
        return [{"name": b["name"], "sha": b["commit"]["sha"], "protected": b.get("protected", False)} for b in bs]

    async def resolve_ref(self, full_name: str, ref: str) -> str:
        o, n = parse_repo_full_name(full_name)
        c = await self._json(f"/repos/{o}/{n}/commits/{validate_ref(ref)}")
        return str(c["sha"])

    async def get_tree(self, full_name: str, ref: str, *, path: str = "") -> dict[str, Any]:
        """Recursive tree for the commit. Returns {sha, truncated, entries:[{path,type,sha,size}]}."""
        o, n = parse_repo_full_name(full_name)
        sha = await self.resolve_ref(full_name, ref)
        t = await self._json(f"/repos/{o}/{n}/git/trees/{sha}", {"recursive": "1"})
        prefix = safe_repo_path(path)
        entries = [
            {
                "path": e["path"],
                "type": "dir" if e["type"] == "tree" else "file",
                "sha": e["sha"],
                "size": e.get("size", 0),
            }
            for e in t["tree"]
            if e["type"] in ("tree", "blob")
            and (not prefix or e["path"] == prefix or e["path"].startswith(prefix + "/"))
        ]
        return {"commit_sha": sha, "truncated": bool(t.get("truncated")), "entries": entries}

    async def read_file(self, full_name: str, path: str, ref: str, *, max_bytes: int | None = None) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        p = safe_repo_path(path)
        if not p:
            raise NotFound("path required")
        limit = max_bytes or self.s.max_file_bytes
        c = await self._json(f"/repos/{o}/{n}/contents/{p}", {"ref": validate_ref(ref)})
        if isinstance(c, list):
            raise GitHubError("path is a directory")
        if c.get("size", 0) > limit:
            return {
                "path": p,
                "sha": c["sha"],
                "size": c["size"],
                "content": "",
                "skipped": f"file larger than {limit} bytes",
            }
        if c.get("encoding") != "base64" or c.get("content") is None:
            blob = await self._json(f"/repos/{o}/{n}/git/blobs/{c['sha']}")
            c = {**c, "content": blob["content"], "encoding": blob["encoding"]}
        raw = base64.b64decode(c["content"])
        if b"\x00" in raw[:8000]:
            return {"path": p, "sha": c["sha"], "size": len(raw), "content": "", "skipped": "binary file"}
        return {
            "path": p,
            "sha": c["sha"],
            "size": len(raw),
            "content": raw.decode("utf-8", errors="replace"),
            "skipped": "",
        }

    async def read_blob(self, full_name: str, blob_sha: str, *, max_bytes: int | None = None) -> str | None:
        o, n = parse_repo_full_name(full_name)
        b = await self._json(f"/repos/{o}/{n}/git/blobs/{blob_sha}")
        if b.get("size", 0) > (max_bytes or self.s.max_file_bytes):
            return None
        raw = base64.b64decode(b["content"]) if b.get("encoding") == "base64" else b["content"].encode()
        if b"\x00" in raw[:8000]:
            return None
        return raw.decode("utf-8", errors="replace")

    async def search_code(self, full_name: str, query: str, *, max_items: int = 20) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        q = f"{query[:200]} repo:{o}/{n}"
        data = await self._json("/search/code", {"q": q, "per_page": min(max_items, 100)})
        return [{"path": i["path"], "sha": i["sha"], "url": i["html_url"]} for i in data.get("items", [])[:max_items]]

    # -- history / collaboration ------------------------------------------------------------
    async def get_commits(
        self, full_name: str, *, ref: str = "", path: str = "", max_items: int = 30
    ) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        params: dict[str, Any] = {}
        if ref:
            params["sha"] = validate_ref(ref)
        if path:
            params["path"] = safe_repo_path(path)
        cs = await self._paginate(f"/repos/{o}/{n}/commits", params, max_items=max_items)
        return [
            {
                "sha": c["sha"],
                "message": c["commit"]["message"][:500],
                "author": (c["commit"]["author"] or {}).get("name", ""),
                "date": (c["commit"]["author"] or {}).get("date", ""),
                "url": c["html_url"],
            }
            for c in cs
        ]

    async def get_commit(self, full_name: str, sha: str) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        c = await self._json(f"/repos/{o}/{n}/commits/{validate_ref(sha)}")
        return {
            "sha": c["sha"],
            "message": c["commit"]["message"][:1000],
            "author": (c["commit"]["author"] or {}).get("name", ""),
            "date": (c["commit"]["author"] or {}).get("date", ""),
            "files": [
                {
                    "path": f["filename"],
                    "status": f["status"],
                    "additions": f["additions"],
                    "deletions": f["deletions"],
                    "patch": (f.get("patch") or "")[:4000],
                }
                for f in c.get("files", [])[:100]
            ],
        }

    async def compare(self, full_name: str, base: str, head: str) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        c = await self._json(f"/repos/{o}/{n}/compare/{validate_ref(base)}...{validate_ref(head)}")
        return {
            "ahead_by": c["ahead_by"],
            "behind_by": c["behind_by"],
            "files": [f["filename"] for f in c.get("files", [])][:300],
        }

    async def get_pull_requests(
        self, full_name: str, *, state: str = "open", max_items: int = 30
    ) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        prs = await self._paginate(
            f"/repos/{o}/{n}/pulls", {"state": _enum(state, ("open", "closed", "all"))}, max_items=max_items
        )
        return [_pr(p) for p in prs]

    async def get_pull_request(self, full_name: str, number: int) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        p = await self._json(f"/repos/{o}/{n}/pulls/{int(number)}")
        files = await self._paginate(f"/repos/{o}/{n}/pulls/{int(number)}/files", max_items=100)
        return {
            **_pr(p),
            "body": (p.get("body") or "")[:6000],
            "additions": p.get("additions", 0),
            "deletions": p.get("deletions", 0),
            "changed_files": p.get("changed_files", 0),
            "head_sha": p["head"]["sha"],
            "base_ref": p["base"]["ref"],
            "files": [
                {
                    "path": f["filename"],
                    "status": f["status"],
                    "additions": f["additions"],
                    "deletions": f["deletions"],
                    "patch": (f.get("patch") or "")[:6000],
                }
                for f in files
            ],
        }

    async def get_issues(self, full_name: str, *, state: str = "open", max_items: int = 30) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        items = await self._paginate(
            f"/repos/{o}/{n}/issues", {"state": _enum(state, ("open", "closed", "all"))}, max_items=max_items
        )
        return [
            {
                "number": i["number"],
                "title": i["title"],
                "state": i["state"],
                "author": i["user"]["login"],
                "labels": [lab["name"] for lab in i.get("labels", [])],
                "body": (i.get("body") or "")[:2000],
                "url": i["html_url"],
                "created_at": i["created_at"],
            }
            for i in items
            if "pull_request" not in i
        ]

    async def get_contributors(self, full_name: str, *, max_items: int = 100) -> list[dict[str, Any]]:
        """Contributors by commit count (GitHub statistics order). Anonymous entries are listed with their email-less name."""
        o, n = parse_repo_full_name(full_name)
        rows = await self._paginate(f"/repos/{o}/{n}/contributors", max_items=max_items)
        return [
            {"login": r.get("login", ""), "contributions": int(r.get("contributions", 0)), "type": r.get("type", "")}
            for r in rows
        ]

    # -- Actions (read-only) ------------------------------------------------------------------------
    async def get_workflow_runs(
        self, full_name: str, *, branch: str = "", status: str = "", max_items: int = 20
    ) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        params: dict[str, Any] = {}
        if branch:
            params["branch"] = validate_ref(branch)
        if status:
            params["status"] = _enum(
                status,
                ("completed", "in_progress", "queued", "success", "failure", "cancelled", "skipped", "timed_out"),
            )
        runs = await self._paginate(f"/repos/{o}/{n}/actions/runs", params, max_items=max_items, key="workflow_runs")
        return [_run(r) for r in runs]

    async def get_workflow_run(self, full_name: str, run_id: int) -> dict[str, Any]:
        o, n = parse_repo_full_name(full_name)
        return _run(await self._json(f"/repos/{o}/{n}/actions/runs/{int(run_id)}"))

    async def get_run_jobs(self, full_name: str, run_id: int) -> list[dict[str, Any]]:
        o, n = parse_repo_full_name(full_name)
        jobs = await self._paginate(f"/repos/{o}/{n}/actions/runs/{int(run_id)}/jobs", max_items=100, key="jobs")
        return [
            {
                "id": j["id"],
                "name": j["name"],
                "status": j["status"],
                "conclusion": j.get("conclusion"),
                "started_at": j.get("started_at"),
                "completed_at": j.get("completed_at"),
                "steps": [
                    {"name": s["name"], "conclusion": s.get("conclusion"), "number": s["number"]}
                    for s in j.get("steps", [])
                ],
            }
            for j in jobs
        ]

    async def get_job_logs(self, full_name: str, job_id: int, *, max_bytes: int = 200_000) -> str:
        """Job log text (tail-truncated). GitHub answers 302 to a signed blob URL; we fetch it WITHOUT our token."""
        o, n = parse_repo_full_name(full_name)
        r = await self._request("GET", f"/repos/{o}/{n}/actions/jobs/{int(job_id)}/logs", raw=True)
        if r.status_code in (301, 302, 307):
            loc = r.headers["location"]
            if not loc.startswith("https://"):
                raise GitHubError("unexpected log redirect")
            async with httpx.AsyncClient(timeout=60) as c:
                lr = await c.get(loc)
                if lr.status_code >= 400:
                    raise GitHubError(f"log download failed ({lr.status_code}); logs may have expired")
                text = lr.text
        else:
            text = r.text
        if len(text) > max_bytes:
            text = "[... truncated, showing tail ...]\n" + text[-max_bytes:]
        return text

    async def post_issue_comment(self, full_name: str, number: int, body: str) -> str:
        """WRITE. Only reachable through the approval-gated MCP tool (ENABLE_WRITE_TOOLS + approved approval)."""
        o, n = parse_repo_full_name(full_name)
        r = await self._client.post(
            f"/repos/{o}/{n}/issues/{int(number)}/comments", json={"body": body}, headers=self._headers()
        )
        if r.status_code >= 400:
            raise GitHubError(f"GitHub rejected the comment ({r.status_code}): {_msg(r)}")
        return str(r.json().get("html_url", ""))

    async def aclose(self) -> None:
        await self._client.aclose()


def _msg(r: httpx.Response) -> str:
    try:
        return str(r.json().get("message", ""))[:200]
    except ValueError:
        return r.text[:200]


def _enum(v: str, allowed: tuple[str, ...]) -> str:
    if v not in allowed:
        from backend.core.errors import ValidationFailed

        raise ValidationFailed(f"must be one of {allowed}")
    return v


def _repo(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "full_name": r["full_name"],
        "default_branch": r.get("default_branch", "main"),
        "description": r.get("description") or "",
        "language": r.get("language") or "",
        "private": r.get("private", False),
        "html_url": r.get("html_url", ""),
        "pushed_at": r.get("pushed_at"),
        "stars": r.get("stargazers_count", 0),
        "size_kb": r.get("size", 0),
        "archived": r.get("archived", False),
    }


def _pr(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "number": p["number"],
        "title": p["title"],
        "state": p["state"],
        "author": p["user"]["login"],
        "draft": p.get("draft", False),
        "head": p["head"]["ref"],
        "base": p["base"]["ref"],
        "url": p["html_url"],
        "created_at": p["created_at"],
        "merged": bool(p.get("merged_at")),
    }


def _run(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "name": r.get("name", ""),
        "status": r["status"],
        "conclusion": r.get("conclusion"),
        "branch": r.get("head_branch", ""),
        "head_sha": r.get("head_sha", ""),
        "event": r.get("event", ""),
        "run_number": r.get("run_number"),
        "run_attempt": r.get("run_attempt", 1),
        "url": r.get("html_url", ""),
        "created_at": r.get("created_at"),
        "run_started_at": r.get("run_started_at"),
        "updated_at": r.get("updated_at"),
        "actor": (r.get("actor") or {}).get("login", ""),
        "workflow_id": r.get("workflow_id"),
        "pull_requests": [p["number"] for p in r.get("pull_requests", [])],
    }
