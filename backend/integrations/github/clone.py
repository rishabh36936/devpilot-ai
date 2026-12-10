"""Safe local clone: argv list (no shell), no hooks, token via env-injected header (never in argv/URL)."""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

from backend.core.config import Settings
from backend.core.errors import GitHubError
from backend.core.safety import parse_repo_full_name, validate_ref
from backend.observability.logging import get_logger

log = get_logger("clone")


def _prepare_dest(root: str, owner: str, name: str, ref: str) -> Path:
    dest = Path(root).resolve() / owner / name / ref.replace("/", "__")
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest


async def shallow_clone(settings: Settings, full_name: str, ref: str, *, timeout_s: int = 180) -> Path:
    owner, name = parse_repo_full_name(full_name)
    validate_ref(ref)
    dest = await asyncio.to_thread(_prepare_dest, settings.clone_dir, owner, name, ref)
    tok = settings.github_token.get_secret_value()
    import base64

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_LFS_SKIP_SMUDGE": "1",
    }
    if tok:  # anonymous clone for public repositories when no token is configured
        env |= {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode(),
        }
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "protocol.file.allow=never",
        "-c",
        "core.symlinks=false",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-tags",
        "--branch",
        ref,
        "--",
        f"https://github.com/{owner}/{name}.git",
        str(dest),
    ]
    try:
        await _run_git(cmd, env, timeout_s)
    except GitHubError:
        if "GIT_CONFIG_COUNT" not in env:
            raise
        # A rejected token fails even public clones. Retry anonymously; the private-repo error is then the real one.
        log.warning("clone_token_failed_retrying_anonymous", repo=full_name)
        await asyncio.to_thread(_prepare_dest, settings.clone_dir, owner, name, ref)
        anon_env = {k: v for k, v in env.items() if not k.startswith("GIT_CONFIG_")}
        await _run_git(cmd, anon_env, timeout_s)
    log.info("cloned", repo=full_name, ref=ref)
    return dest


async def _run_git(cmd: list[str], env: dict[str, str], timeout_s: int) -> None:
    proc = await asyncio.create_subprocess_exec(
        *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout_s)
    except TimeoutError as e:
        proc.kill()
        raise GitHubError("git clone timed out") from e
    if proc.returncode != 0:
        from backend.core.secrets_scan import redact

        raise GitHubError("git clone failed: " + redact(err.decode(errors="replace"))[:300])
