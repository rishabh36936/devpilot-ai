"""Static security and correctness rules. Pure functions, no I/O, no network.

Each rule is a line-level regex. A finding is produced only when a rule matches a real line, so every finding
carries a real path and line number. Confidence belongs to the rule: how specific its pattern is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: str  # security | correctness | performance | readability | tests
    severity: str  # critical | high | medium | low | info
    confidence: float
    pattern: re.Pattern[str]
    languages: tuple[str, ...]  # extensions without dot; ("*",) means every scanned file
    title: str
    explanation: str
    fix_before: str
    fix_after: str


PY = ("py",)
JS = ("js", "jsx", "ts", "tsx", "mjs", "cjs")
ANY = ("*",)


def _r(
    rule_id: str,
    category: str,
    severity: str,
    confidence: float,
    regex: str,
    langs: tuple[str, ...],
    title: str,
    explanation: str,
    before: str,
    after: str,
) -> Rule:
    return Rule(rule_id, category, severity, confidence, re.compile(regex), langs, title, explanation, before, after)


RULES: tuple[Rule, ...] = (
    _r(
        "PY-YAML-UNSAFE-LOAD",
        "security",
        "high",
        0.9,
        r"\byaml\.load\s*\((?![^)]*Loader\s*=\s*(?:yaml\.)?SafeLoader)",
        PY,
        "yaml.load without SafeLoader",
        "yaml.load() without SafeLoader can construct arbitrary Python objects from untrusted input.",
        "data = yaml.load(stream)",
        "data = yaml.safe_load(stream)",
    ),
    _r(
        "PY-PICKLE-LOAD",
        "security",
        "high",
        0.8,
        r"\bpickle\.loads?\s*\(",
        PY,
        "Unsafe deserialization with pickle",
        "pickle executes code embedded in the payload. Only acceptable for fully trusted data.",
        "obj = pickle.loads(payload)",
        "obj = json.loads(payload)  # or a schema-validated format",
    ),
    _r(
        "PY-SHELL-TRUE",
        "security",
        "high",
        0.85,
        r"\bsubprocess\.\w+\(.*shell\s*=\s*True",
        PY,
        "subprocess call with shell=True",
        "shell=True hands the string to /bin/sh. Any interpolated value becomes a command injection risk.",
        'subprocess.run(f"git log {ref}", shell=True)',
        'subprocess.run(["git", "log", ref], check=True)',
    ),
    _r(
        "PY-OS-SYSTEM",
        "security",
        "high",
        0.8,
        r"\bos\.system\s*\(",
        PY,
        "os.system call",
        "os.system runs a shell command. Arguments built from data are an injection risk.",
        'os.system(f"rm -rf {path}")',
        "shutil.rmtree(path)",
    ),
)

_MORE_SECURITY: tuple[Rule, ...] = (
    _r(
        "PY-EVAL-EXEC",
        "security",
        "high",
        0.7,
        r"(?<![\w.])(?:eval|exec)\s*\([^)\n]*[A-Za-z_]",
        PY,
        "eval or exec on a computed value",
        "eval/exec on data that may come from a request, file or repo content allows arbitrary code execution.",
        "result = eval(user_expr)",
        "result = ast.literal_eval(user_expr)",
    ),
    _r(
        "PY-REQUESTS-NO-VERIFY",
        "security",
        "high",
        0.9,
        r"\b(?:requests|httpx)\.\w+\(.*verify\s*=\s*False",
        PY,
        "TLS certificate verification disabled",
        "verify=False accepts any certificate, so traffic can be intercepted by a man in the middle.",
        "requests.get(url, verify=False)",
        "requests.get(url, timeout=10)  # keep verification on",
    ),
    _r(
        "PY-SQL-FSTRING",
        "security",
        "high",
        0.7,
        r"\b(?:execute|executemany|raw)\s*\(\s*f[\"'](?i:\s*select|\s*insert|\s*update|\s*delete).*\{",
        PY,
        "SQL built with an f-string",
        "Interpolating values into SQL text enables SQL injection. Use bound parameters.",
        'cur.execute(f"SELECT * FROM users WHERE id = {uid}")',
        'cur.execute("SELECT * FROM users WHERE id = %s", (uid,))',
    ),
    _r(
        "PY-TARFILE-EXTRACTALL",
        "security",
        "medium",
        0.7,
        r"\.extractall\s*\(",
        PY,
        "tarfile/zipfile extractall without path checks",
        "Archive members with ../ or absolute paths can write outside the target directory (path traversal).",
        "tar.extractall(dest)",
        "validate every member path resolves under dest before extracting",
    ),
    _r(
        "PY-JINJA-NO-AUTOESCAPE",
        "security",
        "medium",
        0.7,
        r"\bautoescape\s*=\s*False",
        PY,
        "Template autoescape disabled",
        "Disabling autoescape lets untrusted values render as raw HTML (cross-site scripting).",
        "Environment(autoescape=False)",
        "Environment(autoescape=True)",
    ),
    _r(
        "JS-INNERHTML",
        "security",
        "medium",
        0.6,
        r"\.innerHTML\s*=|dangerouslySetInnerHTML",
        JS,
        "Raw HTML assignment",
        "Assigning innerHTML or dangerouslySetInnerHTML with data that is not sanitised causes XSS.",
        "el.innerHTML = userInput",
        "el.textContent = userInput",
    ),
    _r(
        "JS-CHILD-PROCESS-EXEC",
        "security",
        "high",
        0.75,
        r"\bchild_process\b.*\bexec\s*\(\s*[`\"'][^`\"']*\$\{|\bexec\s*\(\s*`[^`]*\$\{",
        JS,
        "child_process exec with interpolated command",
        "exec() runs through a shell. Interpolating values into the command string is a command injection risk.",
        "exec(`git log ${ref}`)",
        "execFile('git', ['log', ref])",
    ),
    _r(
        "JS-EVAL",
        "security",
        "high",
        0.7,
        r"(?<![\w.])eval\s*\(|new Function\s*\(",
        JS,
        "eval or Function constructor",
        "eval and new Function run arbitrary strings as code.",
        "eval(payload)",
        "JSON.parse(payload)",
    ),
)

_CORRECTNESS: tuple[Rule, ...] = (
    _r(
        "PY-BARE-EXCEPT",
        "correctness",
        "low",
        0.9,
        r"^\s*except\s*:",
        PY,
        "Bare except",
        "A bare except also catches KeyboardInterrupt and SystemExit, which hides shutdown signals and real errors.",
        "except:\n    handle()",
        "except Exception:\n    handle()",
    ),
    _r(
        "PY-SWALLOWED-EXCEPTION",
        "correctness",
        "medium",
        0.7,
        r"^\s*except\s+(?:Base)?Exception(?:\s+as\s+\w+)?\s*:\s*(?:pass|\.\.\.)\s*$",
        PY,
        "Exception silently swallowed",
        "An exception handler that only passes hides failures and makes bugs very hard to trace.",
        "except Exception:\n    pass",
        "except Exception:\n    logger.exception('operation failed')\n    raise",
    ),
    _r(
        "PY-MUTABLE-DEFAULT",
        "correctness",
        "medium",
        0.85,
        r"^\s*def\s+\w+\(.*=\s*(?:\[\]|\{\}|set\(\)|list\(\)|dict\(\))",
        PY,
        "Mutable default argument",
        "A mutable default is created once and shared across calls, so state leaks between requests.",
        "def add(item, bucket=[]):",
        "def add(item, bucket=None):\n    bucket = [] if bucket is None else bucket",
    ),
    _r(
        "PY-REQUESTS-NO-TIMEOUT",
        "performance",
        "low",
        0.6,
        r"\brequests\.(?:get|post|put|delete|patch|request)\s*\((?![^)]*timeout\s*=)",
        PY,
        "HTTP call without timeout",
        "Without a timeout a stalled remote host blocks the worker thread indefinitely.",
        "requests.get(url)",
        "requests.get(url, timeout=10)",
    ),
    _r(
        "JS-FETCH-NO-ERROR-CHECK",
        "correctness",
        "low",
        0.4,
        r"^\s*(?:await\s+)?fetch\s*\(",
        JS,
        "fetch call result used without a status check",
        "fetch() resolves on HTTP 4xx and 5xx responses. Check response.ok before reading the body.",
        "const data = await (await fetch(url)).json()",
        "const res = await fetch(url)\nif (!res.ok) throw new Error(res.statusText)\nconst data = await res.json()",
    ),
)

ALL_RULES: tuple[Rule, ...] = RULES + _MORE_SECURITY + _CORRECTNESS
RULE_BY_ID: dict[str, Rule] = {r.rule_id: r for r in ALL_RULES}
