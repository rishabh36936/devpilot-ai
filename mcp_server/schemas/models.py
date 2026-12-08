"""Typed output schemas for every MCP tool (FastMCP derives the tool outputSchema from these)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RepoInfo(M):
    full_name: str
    default_branch: str = ""
    description: str = ""
    language: str = ""
    private: bool = False
    html_url: str = ""


class RepoList(M):
    repos: list[RepoInfo]


class RepoMetadata(RepoInfo):
    pushed_at: str | None = None
    stars: int = 0
    size_kb: int = 0
    archived: bool = False
    indexed_branches: list[str] = Field(default_factory=list)
    indexed_commit: str = ""


class BranchInfo(M):
    name: str
    sha: str
    protected: bool = False


class BranchList(M):
    branches: list[BranchInfo]


class TreeEntry(M):
    path: str
    type: str
    sha: str
    size: int = 0


class TreeResult(M):
    commit_sha: str
    truncated: bool
    total: int
    entries: list[TreeEntry]


class FileContent(M):
    path: str
    sha: str
    size: int
    content: str
    skipped: str = ""
    language: str = ""
    commit_sha: str = ""
    start_line: int = 1
    end_line: int = 0
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class CodeSearchHit(M):
    path: str
    sha: str
    url: str = ""


class CodeSearchResult(M):
    query: str
    hits: list[CodeSearchHit]


class CommitInfo(M):
    sha: str
    message: str
    author: str = ""
    date: str = ""
    url: str = ""


class CommitHistory(M):
    commits: list[CommitInfo]


class PRInfo(M):
    number: int
    title: str
    state: str
    author: str
    draft: bool = False
    head: str = ""
    base: str = ""
    url: str = ""
    created_at: str = ""
    merged: bool = False


class PRList(M):
    pull_requests: list[PRInfo]


class PRFile(M):
    path: str
    status: str
    additions: int = 0
    deletions: int = 0
    patch: str = ""


class PRDetails(PRInfo):
    body: str = ""
    additions: int = 0
    deletions: int = 0
    changed_files: int = 0
    head_sha: str = ""
    base_ref: str = ""
    files: list[PRFile] = Field(default_factory=list)
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class RunInfo(M):
    id: int
    name: str = ""
    status: str
    conclusion: str | None = None
    branch: str = ""
    head_sha: str = ""
    event: str = ""
    run_number: int | None = None
    run_attempt: int = 1
    url: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    actor: str = ""
    pull_requests: list[int] = Field(default_factory=list)


class RunList(M):
    runs: list[RunInfo]


class JobStep(M):
    name: str
    conclusion: str | None = None
    number: int = 0


class JobLog(M):
    id: int
    name: str
    status: str
    conclusion: str | None = None
    steps: list[JobStep] = Field(default_factory=list)
    failed_steps: list[str] = Field(default_factory=list)
    log_excerpt: str = ""
    log_truncated: bool = False


class RunLogs(M):
    run: RunInfo
    jobs: list[JobLog]
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class IssueInfo(M):
    number: int
    title: str
    state: str
    author: str = ""
    labels: list[str] = Field(default_factory=list)
    body: str = ""
    url: str = ""
    created_at: str = ""


class IssueList(M):
    issues: list[IssueInfo]
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class IndexedHit(M):
    n: int
    repo: str
    branch: str
    path: str
    symbol: str = ""
    chunk_type: str = ""
    start_line: int = 0
    end_line: int = 0
    commit_sha: str = ""
    score: float = 0.0
    text: str = ""


class IndexedSearchResult(M):
    query: str
    query_class: str
    evidence_ok: bool
    evidence_note: str
    hits: list[IndexedHit]
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class CodeContext(M):
    target: str
    found: bool
    chunks: list[IndexedHit]
    untrusted: bool = True
    injection_signals: list[str] = Field(default_factory=list)


class StackFrameOut(M):
    file: str
    line: int
    function: str
    in_repo: bool
    repo_path: str = ""
    symbol: str = ""
    context: str = ""
    commit_sha: str = ""


class StackTraceAnalysis(M):
    language: str
    exception: str
    message: str
    caused_by: list[str]
    frames: list[StackFrameOut]
    root_frame_index: int | None = None
    signature: str = ""
    notes: list[str] = Field(default_factory=list)
    untrusted: bool = True


class IncidentInfo(M):
    id: str
    kind: str
    signature: str
    summary: str
    root_cause: str
    resolution: str
    run_id: str = ""
    commit_sha: str = ""
    similarity: float
    created_at: str = ""


class IncidentList(M):
    incidents: list[IncidentInfo]


class CoverageReport(M):
    available: bool
    source: str = ""
    line_rate: float | None = None
    branch_rate: float | None = None
    files: list[dict[str, Any]] = Field(default_factory=list)
    reason: str = ""


class ApprovalRequest(M):
    approval_id: str
    status: str
    action: str
    message: str


class WriteResult(M):
    ok: bool
    url: str = ""
    message: str = ""
