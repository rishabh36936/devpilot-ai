"""Lint GitHub Actions workflow files. Each finding cites a real line of the workflow file."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

import yaml

# Minimum major versions this checker accepts. A snapshot: confirm the latest release before acting on it.
ACTION_FLOORS: dict[str, int] = {
    "actions/checkout": 4,
    "actions/setup-python": 4,
    "actions/setup-node": 4,
    "actions/setup-java": 4,
    "actions/cache": 4,
    "actions/upload-artifact": 4,
    "actions/download-artifact": 4,
}
_USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?(?P<ref>[^'\"\s#]+)")
_UNTRUSTED = re.compile(
    r"\$\{\{\s*github\.(?:event\.(?:issue|pull_request|comment|review|discussion)\.(?:title|body)|head_ref)"
)
_SECRET_ECHO = re.compile(r"\becho\b.*\$\{\{\s*secrets\.")
_CURL_PIPE = re.compile(r"curl[^\n|]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")
_INSTALL = re.compile(r"\b(?:pip install|npm (?:install|ci)|yarn install|pnpm install|mvn |gradle |go build|go test)\b")


@dataclass
class LintFinding:
    rule: str
    category: str  # security | performance | correctness | reliability
    severity: str
    confidence: float
    path: str
    line: int
    title: str
    explanation: str
    suggested_fix: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _line_of(lines: list[str], pattern: re.Pattern[str], start: int = 0) -> int:
    for i in range(start, len(lines)):
        if pattern.search(lines[i]):
            return i + 1
    return 1


def _job_line(lines: list[str], job: str) -> int:
    return _line_of(lines, re.compile(rf"^\s{{2}}{re.escape(job)}:\s*$"))


_SHA_REF = re.compile(r"^[0-9a-f]{40}$")
_TAG = re.compile(r"^v?(\d+)(?:\.\d+)*$")
_VERSION_COMMENT = re.compile(r"#\s*v?(\d+)(?:\.\d+)*")


def _major(ref: str, line: str = "") -> int | None:
    """Major version of a ref. For a full commit SHA, the version comes from a trailing '# vN' comment on the line.
    Without either, the version is unknown and the caller must not flag it."""
    ver = ref.partition("@")[2]
    if _SHA_REF.match(ver):
        m = _VERSION_COMMENT.search(line)
        return int(m.group(1)) if m else None
    m = _TAG.match(ver)
    return int(m.group(1)) if m else None


def _step_runs(job: dict[str, Any]) -> list[str]:
    return [str(s.get("run", "")) for s in job.get("steps") or [] if isinstance(s, dict)]


def _uses_refs(job: dict[str, Any]) -> list[str]:
    return [str(s.get("uses", "")) for s in job.get("steps") or [] if isinstance(s, dict) and s.get("uses")]


def lint_workflow(path: str, text: str) -> list[LintFinding]:
    """Lint one workflow file. An unparsable file is reported as a finding, not skipped."""
    lines = text.splitlines()
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        line = (mark.line + 1) if mark is not None else 1
        return [
            LintFinding(
                "WF-PARSE",
                "correctness",
                "high",
                1.0,
                path,
                line,
                "Workflow file does not parse",
                f"YAML error ({type(e).__name__}). GitHub will reject this workflow.",
                "Fix the YAML syntax.",
            )
        ]
    if not isinstance(doc, dict):
        return []
    out: list[LintFinding] = []
    triggers = doc.get("on", doc.get(True))
    prt = triggers == "pull_request_target" or (
        isinstance(triggers, (dict, list)) and "pull_request_target" in triggers
    )
    if prt:
        for name, job in (doc.get("jobs") or {}).items():
            steps = job.get("steps") if isinstance(job, dict) else None
            for s in steps or []:
                if isinstance(s, dict) and str(s.get("uses", "")).startswith("actions/checkout"):
                    ref_val = str((s.get("with") or {}).get("ref", ""))
                    if "head" in ref_val:
                        out.append(
                            LintFinding(
                                "WF-PRT-CHECKOUT",
                                "security",
                                "high",
                                0.8,
                                path,
                                _line_of(lines, re.compile(r"pull_request_target")),
                                f"pull_request_target checks out PR code (job '{name}')",
                                "pull_request_target runs with a write token and secrets. Checking out untrusted PR "
                                "code there lets that code use them.",
                                "Use pull_request, or do not check out the PR head in a pull_request_target job.",
                            )
                        )
    if "permissions" not in doc:
        out.append(
            LintFinding(
                "WF-PERMISSIONS",
                "security",
                "low",
                0.7,
                path,
                1,
                "No top-level permissions block",
                "Without permissions the GITHUB_TOKEN gets the repository default, which may include write access.",
                "permissions:\n  contents: read",
            )
        )
    for name, job in (doc.get("jobs") or {}).items():
        if not isinstance(job, dict):
            continue
        jl = _job_line(lines, str(name))
        if "timeout-minutes" not in job:
            out.append(
                LintFinding(
                    "WF-NO-TIMEOUT",
                    "reliability",
                    "low",
                    0.6,
                    path,
                    jl,
                    f"Job '{name}' has no timeout-minutes",
                    "A hung job runs until GitHub's default 6-hour limit and consumes runner minutes.",
                    "timeout-minutes: 30",
                )
            )
        runs = _step_runs(job)
        refs = _uses_refs(job)
        for ref in refs:
            base, _, ver_part = ref.partition("@")
            rl = _line_of(lines, re.compile(re.escape(ref)), jl - 1)
            rtext = lines[rl - 1] if 0 < rl <= len(lines) else ""
            if not ver_part and not ref.startswith(("./", "docker://")):
                out.append(
                    LintFinding(
                        "WF-ACTION-UNPINNED",
                        "security",
                        "medium",
                        0.9,
                        path,
                        rl,
                        f"Action {base} has no version",
                        "An action without a ref runs whatever the default branch currently contains.",
                        f"uses: {base}@<full commit SHA or major tag>",
                    )
                )
            elif ver_part in ("main", "master", "latest"):
                out.append(
                    LintFinding(
                        "WF-ACTION-BRANCH",
                        "security",
                        "medium",
                        0.9,
                        path,
                        rl,
                        f"Action {base} pinned to a branch",
                        f"@{ver_part} moves with every push to that branch, so a compromised or breaking change lands "
                        "in your builds without review.",
                        f"uses: {base}@<full commit SHA>",
                    )
                )
            floor = ACTION_FLOORS.get(base)
            major = _major(ref, rtext)
            if floor and major is not None and major < floor:
                out.append(
                    LintFinding(
                        "WF-ACTION-OLD",
                        "reliability",
                        "low",
                        0.7,
                        path,
                        rl,
                        f"{base}@v{major} is below the checker floor",
                        f"Major version v{major} is older than v{floor}, the floor this checker uses. Older majors "
                        "can be deprecated by GitHub. Confirm the current release before changing it.",
                        f"uses: {base}@v{floor}",
                    )
                )
        for run in runs:
            for rx, rule, cat, sev, conf, title, why, fix in (
                (
                    _UNTRUSTED,
                    "WF-SCRIPT-INJECTION",
                    "security",
                    "high",
                    0.9,
                    "Untrusted event text interpolated into a shell script",
                    "Issue, PR and comment titles or bodies are attacker-controlled. Interpolating them into run: lets "
                    "them inject shell commands.",
                    'Pass the value through env: and reference it as "$VAR" in the script.',
                ),
                (
                    _SECRET_ECHO,
                    "WF-SECRET-ECHO",
                    "security",
                    "high",
                    0.8,
                    "Secret echoed to the log",
                    "Printing a secret writes it to the run log, where anyone with read access can see it.",
                    "Remove the echo. Pass secrets through env: only to steps that need them.",
                ),
                (
                    _CURL_PIPE,
                    "WF-CURL-PIPE",
                    "security",
                    "medium",
                    0.8,
                    "curl piped to a shell",
                    "Executing a downloaded script without verification runs whatever the server returns.",
                    "Download to a file, verify a checksum, then run it.",
                ),
            ):
                if rx.search(run):
                    out.append(
                        LintFinding(
                            rule, cat, sev, conf, path, _line_of(lines, rx), f"{title} (job '{name}')", why, fix
                        )
                    )
        cached = any(ref.startswith("actions/cache") for ref in refs) or any(
            isinstance(s, dict)
            and s.get("uses", "").startswith("actions/setup-")
            and isinstance(s.get("with"), dict)
            and s["with"].get("cache")
            for s in job.get("steps") or []
        )
        if any(_INSTALL.search(r) for r in runs) and not cached:
            out.append(
                LintFinding(
                    "WF-NO-CACHE",
                    "performance",
                    "low",
                    0.6,
                    path,
                    jl,
                    f"Job '{name}' installs dependencies without caching",
                    "Dependencies are re-downloaded on every run. Caching them usually cuts install time substantially.",
                    "Use the cache: input of actions/setup-python, actions/setup-node, or an actions/cache step.",
                )
            )
    return out
