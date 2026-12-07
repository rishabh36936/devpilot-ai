"""Standalone MCP verification: connect to a running MCP server, discover tools, call one. No backend needed.

INTERNAL_SIGNING_KEY=... python scripts/mcp_smoke.py [url] [owner/name]
"""

import asyncio
import json
import os
import sys

os.environ.setdefault("DEVPILOT_ENV", "development")
os.environ.setdefault("AUTH_MODE", "dev")
os.environ.setdefault("DEV_AUTH_SECRET", "dev-only-secret-0123456789-abcdefghijkl")


async def main(url: str, repo: str) -> None:
    from backend.agents.mcp_client import Toolbox
    from backend.core.config import get_settings

    s = get_settings()
    box = await Toolbox.open(s, user_id="smoke", email="smoke@local", role="DEVELOPER", repos=[repo], url=url)
    print(f"discovered {len(box.names())} tools:", ", ".join(box.names()))
    r = await box.call("get_branches", {"repo": repo, "limit": 3})
    print("get_branches ->", r.ok, json.dumps(r.data)[:200], r.error)
    r = await box.call("search_indexed_repository", {"repo": repo, "query": "SignatureExpired exception", "top_k": 2})
    print(
        "search_indexed_repository ->",
        r.ok,
        [(h["path"], h["symbol"]) for h in (r.data or {}).get("hits", [])],
        r.error,
    )
    r = await box.call("get_branches", {"repo": "someone/else"})
    print("unauthorised repo ->", r.ok, r.error)


if __name__ == "__main__":
    asyncio.run(
        main(
            sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001/mcp",
            sys.argv[2] if len(sys.argv) > 2 else "pallets/itsdangerous",
        )
    )
