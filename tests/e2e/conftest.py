"""Live-server fixtures: a real uvicorn backend in dev-auth mode on a free port (no mocks)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def live_backend():
    port = _free_port()
    tmp = tempfile.mkdtemp(prefix="dp-e2e-")
    env = {
        **os.environ,
        "DEVPILOT_ENV": "development",
        "AUTH_MODE": "dev",
        "DEV_AUTH_SECRET": "e2e-dev-secret-0123456789-abcdefghij",
        "DATABASE_URL": f"sqlite+aiosqlite:///{tmp}/e2e.db",
        "QDRANT_URL": "",
        "QDRANT_LOCAL_PATH": f"{tmp}/qdrant",
        # Keep the document library isolated per run; defaults are repo-relative under data/.
        "DOCS_DIR": f"{tmp}/docs",
        "QDRANT_DOCS_PATH": f"{tmp}/qdrant-docs",
        "ADMIN_EMAILS": "admin@example.com",
        "RATE_LIMIT_PER_MINUTE": "100000",
        "PYTHONPATH": str(ROOT),
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:create_app",
            "--factory",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        raise RuntimeError("backend did not start: " + (proc.stdout.read().decode() if proc.stdout else ""))
    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture
def frontend_env(live_backend, monkeypatch):
    monkeypatch.setenv("BACKEND_URL", live_backend)
    monkeypatch.setenv("FRONTEND_AUTH_MODE", "dev")
    return live_backend
