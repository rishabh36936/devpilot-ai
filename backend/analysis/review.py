"""Review a unified diff. Comments attach only to lines the diff adds, so every comment cites a real line."""

from __future__ import annotations

import posixpath
import re
from dataclasses import asdict, dataclass, field

from backend.analysis.rules import ALL_RULES
from backend.analysis.scanner import SECRET_SEVERITY, _ext, _fix_diff, should_scan
from backend.core.secrets_scan import find_secrets, redact

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,\d+)? @@")
_TEST_HINT = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$")
_CODE_EXT = ("py", "js", "jsx", "ts", "tsx", "go", "java", "kt", "rb", "php")


@dataclass
class Comment:
    category: str
    severity: str
    confidence: float
    path: str
    line: int  # new-file line number; 0 = file level (for example, missing tests)
    title: str
    body: str
    snippet: str
    suggested_patch: str
    source: str  # "rule" | "secret" | "tests"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass
class ReviewResult:
    comments: list[Comment] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    added_lines: int = 0
    removed_lines: int = 0
    verdict: str = ""
    verdict_reason: str = ""
    summary: dict[str, int] = field(default_factory=dict)


def parse_unified_diff(patch: str) -> dict[str, list[tuple[int, str]]]:
    """Map each changed file to its added lines as (new_line_number, text). Deleted files are skipped."""
    out: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    new_line = 0
    for raw in patch.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target == "/dev/null":
                current = None
            else:
                current = target[2:] if target.startswith("b/") else target
                out.setdefault(current, [])
            continue
        m = _HUNK.match(raw)
        if m:
            new_line = int(m["start"])
            continue
        if current is None or raw.startswith(("--- ", "diff ", "index ")):
            continue
        if raw.startswith("+"):
            out[current].append((new_line, raw[1:]))
            new_line += 1
        elif raw.startswith("-"):
            continue
        elif raw.startswith(" ") or raw == "":
            new_line += 1
    return out


def _count_removed(patch: str) -> int:
    return sum(1 for ln in patch.splitlines() if ln.startswith("-") and not ln.startswith("---"))


def _line_comments(path: str, line_no: int, text: str) -> list[Comment]:
    out: list[Comment] = []
    ext = _ext(path)
    for rule in ALL_RULES:
        if "*" not in rule.languages and ext not in rule.languages:
            continue
        if rule.pattern.search(text):
            out.append(
                Comment(
                    rule.category,
                    rule.severity,
                    rule.confidence,
                    path,
                    line_no,
                    rule.title,
                    f"{rule.explanation} Changed in this diff at line {line_no}.",
                    redact(text.strip())[:300],
                    _fix_diff(path, line_no, rule.fix_before, rule.fix_after),
                    "rule",
                )
            )
    for f in find_secrets(text):
        out.append(
            Comment(
                "security",
                SECRET_SEVERITY.get(f.kind, "high"),
                0.9,
                path,
                line_no,
                f"Possible hardcoded secret ({f.kind.replace('_', ' ')})",
                "A value in an added line matches a secret format. Rotate it and load it from configuration.",
                redact(text.strip())[:300],
                _fix_diff(path, line_no, redact(text.strip()), "# value read from the environment"),
                "secret",
            )
        )
        break
    return out


def _verdict(comments: list[Comment]) -> tuple[str, str]:
    """Merge readiness from the comments. Only high-confidence blockers block the merge."""
    blockers = [c for c in comments if c.severity == "critical" or (c.severity == "high" and c.confidence >= 0.7)]
    if blockers:
        return (
            "not ready",
            f"{len(blockers)} high-confidence blocking finding(s), first at {blockers[0].path}:{blockers[0].line}",
        )
    serious = [c for c in comments if c.severity in ("high", "medium")]
    if serious:
        return "changes suggested", f"{len(serious)} medium or high finding(s) to review before merge"
    if comments:
        return "ready with notes", f"{len(comments)} low-severity note(s); no blocking findings"
    return "ready", "No rule fired on added lines. This is not a guarantee: the rule set is small."


def review_patch(patch: str) -> ReviewResult:
    """Review a unified diff. Each comment cites a file and a new-file line number from the diff."""
    added = parse_unified_diff(patch)
    comments: list[Comment] = []
    code_changed: list[str] = []
    tests_changed = False
    for path, lines in added.items():
        if _TEST_HINT.search(path):
            tests_changed = True
        elif _ext(path) in _CODE_EXT and should_scan(path):
            code_changed.append(path)
        for line_no, text in lines:
            comments.extend(_line_comments(path, line_no, text))
    if code_changed and not tests_changed:
        for path in code_changed:
            first = added[path][0][0] if added[path] else 0
            name = posixpath.basename(path)
            comments.append(
                Comment(
                    "tests",
                    "low",
                    0.5,
                    path,
                    first,
                    "No test changed in this diff",
                    f"{name} changed but no test file in this diff. Add a test that exercises the changed behaviour.",
                    "",
                    "",
                    "tests",
                )
            )
    comments.sort(key=lambda c: (c.path, c.line, c.category))
    verdict, reason = _verdict(comments)
    summary = {c: 0 for c in ("critical", "high", "medium", "low", "info")}
    for c in comments:
        summary[c.severity] = summary.get(c.severity, 0) + 1
    return ReviewResult(
        comments=comments,
        files=sorted(added),
        added_lines=sum(len(v) for v in added.values()),
        removed_lines=_count_removed(patch),
        verdict=verdict,
        verdict_reason=reason,
        summary=summary,
    )
