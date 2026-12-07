from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = [
    "OPENROUTER_API_KEY",
    "GITHUB_TOKEN",
    "INTERNAL_SIGNING_KEY",
    "DEV_AUTH_SECRET",
    "QDRANT_API_KEY",
    "DATABASE_URL",
]


def test_frontend_never_imports_backend_or_reads_backend_secrets():
    for f in (ROOT / "frontend").rglob("*.py"):
        src = f.read_text()
        assert not re.search(r"^\s*(from|import)\s+(backend|mcp_server)\b", src, re.M), f"{f} imports backend code"
        for name in FORBIDDEN:
            assert name not in src, f"{f} references backend secret {name}"


def test_no_key_shaped_strings_in_repo():
    pat = re.compile(
        r"sk-or-v1-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AIza[0-9A-Za-z_\-]{35}"
    )
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    for rel in out:
        p = ROOT / rel
        if p.is_file() and p.stat().st_size < 2_000_000:
            assert not pat.search(p.read_text(errors="ignore")), f"key-shaped string in {rel}"
