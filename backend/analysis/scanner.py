"""Scan source text for security and correctness findings. Every finding points at a real line of the file."""

from __future__ import annotations

import difflib
import hashlib
import posixpath
from collections.abc import Iterator
from dataclasses import asdict, dataclass

from backend.analysis.rules import ALL_RULES
from backend.core.secrets_scan import find_secrets, redact

MAX_FILE_BYTES = 300_000
SKIP_DIR_PARTS = frozenset(
    {"node_modules", "vendor", ".git", "dist", "build", "__pycache__", ".venv", "venv", "third_party", "site-packages"}
)
SCAN_EXTENSIONS = frozenset(
    {
        "py",
        "js",
        "jsx",
        "ts",
        "tsx",
        "mjs",
        "cjs",
        "java",
        "go",
        "rb",
        "php",
        "kt",
        "yml",
        "yaml",
        "sh",
        "toml",
        "ini",
        "cfg",
        "env",
        "txt",
    }
)
SECRET_SEVERITY = {
    "private_key": "critical",
    "aws_access_key": "critical",
    "github_token": "critical",
    "anthropic_key": "critical",
    "openrouter_key": "high",
    "openai_like_key": "high",
    "google_api_key": "high",
    "slack_token": "high",
    "jwt": "medium",
    "url_credentials": "high",
    "generic_assignment": "medium",
}
SECRET_CONFIDENCE = {"generic_assignment": 0.5, "jwt": 0.6, "url_credentials": 0.7}


@dataclass
class Finding:
    rule_id: str
    category: str
    severity: str
    confidence: float
    path: str
    line: int
    title: str
    explanation: str
    snippet: str
    fix_diff: str
    source: str  # "static" or "secret"

    @property
    def id(self) -> str:
        return hashlib.sha256(f"{self.rule_id}|{self.path}|{self.line}".encode()).hexdigest()[:12]

    def to_dict(self) -> dict[str, object]:
        return {"id": self.id, **asdict(self)}


def should_scan(path: str, size: int = 0) -> bool:
    parts = path.split("/")
    if any(p in SKIP_DIR_PARTS for p in parts[:-1]):
        return False
    if size and size > MAX_FILE_BYTES:
        return False
    ext = posixpath.splitext(path)[1].lstrip(".").lower()
    return ext in SCAN_EXTENSIONS or posixpath.basename(path) in {"Dockerfile", "Makefile", ".env"}


def _ext(path: str) -> str:
    return posixpath.splitext(path)[1].lstrip(".").lower()


def _fix_diff(path: str, line_no: int, before: str, after: str) -> str:
    """Unified diff of the suggested replacement, built from the rule's example text."""
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        lineterm="",
        n=0,
    )
    body = [ln for ln in diff if not ln.startswith(("---", "+++"))]
    return "\n".join([f"--- a/{path}", f"+++ b/{path}", f"@@ line {line_no} @@", *body])


def scan_text(path: str, text: str) -> list[Finding]:
    """Run every applicable rule and the secret patterns over one file. Returns findings sorted by line."""
    ext = _ext(path)
    lines = text.splitlines()
    out: list[Finding] = []
    seen: set[tuple[str, int]] = set()
    for idx, raw in enumerate(lines, start=1):
        for rule in ALL_RULES:
            if "*" not in rule.languages and ext not in rule.languages:
                continue
            if not rule.pattern.search(raw) or (rule.rule_id, idx) in seen:
                continue
            seen.add((rule.rule_id, idx))
            out.append(
                Finding(
                    rule.rule_id,
                    rule.category,
                    rule.severity,
                    rule.confidence,
                    path,
                    idx,
                    rule.title,
                    rule.explanation,
                    redact(raw.strip())[:300],
                    _fix_diff(path, idx, rule.fix_before, rule.fix_after),
                    "static",
                )
            )
    out.extend(_secret_findings(path, text, lines))
    out.sort(key=lambda f: (f.line, f.rule_id))
    return out


def _secret_findings(path: str, text: str, lines: list[str]) -> list[Finding]:
    out: list[Finding] = []
    seen: set[int] = set()
    for f in find_secrets(text):
        line_no = text.count("\n", 0, f.start) + 1
        if line_no in seen:
            continue
        seen.add(line_no)
        raw = lines[line_no - 1] if line_no <= len(lines) else ""
        shown = redact(raw.strip())[:300]
        out.append(
            Finding(
                rule_id=f"SECRET-{f.kind.upper()}",
                category="security",
                severity=SECRET_SEVERITY.get(f.kind, "high"),
                confidence=SECRET_CONFIDENCE.get(f.kind, 0.9),
                path=path,
                line=line_no,
                title=f"Possible hardcoded secret ({f.kind.replace('_', ' ')})",
                explanation=(
                    "A value matching a known secret format is committed in source. Treat it as leaked: rotate it, "
                    "then load it from the environment or a secret manager."
                ),
                snippet=shown,
                fix_diff=_fix_diff(
                    path,
                    line_no,
                    shown,
                    "# value removed: read it from the environment or a secret manager",
                ),
                source="secret",
            )
        )
    return out


def scan_files(files: Iterator[tuple[str, str]]) -> Iterator[Finding]:
    """Yield findings file by file so a caller can stream them as they are found."""
    for path, text in files:
        yield from scan_text(path, text)
