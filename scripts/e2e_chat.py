"""Real end-to-end chat via the frontend ApiClient (SSE contract). Usage: e2e_chat.py <mode> <message> [repo] [extra json]"""

import json
import sys
import time

from frontend.services.api_client import ApiClient

import os
BASE = os.environ.get("BACKEND_URL", "http://localhost:8000")


def main() -> None:
    mode, msg = sys.argv[1], sys.argv[2]
    repo = sys.argv[3] if len(sys.argv) > 3 else "pallets/itsdangerous"
    extra = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
    tok = {}
    api = ApiClient(BASE, lambda: tok.get("t"))
    tok["t"] = api.dev_login("admin@example.com", "ADMIN")["access_token"]
    t0 = time.time()
    text = []
    for it in api.stream("/chat/stream", {"message": msg, **({"repo": repo} if repo not in ("", "-") else {}), "mode": mode, **extra}):
        d = it.data
        if it.event == "token":
            text.append(d["text"])
        elif it.event in (
            "route",
            "agent_start",
            "tool_call",
            "tool_result",
            "retrieval",
            "error",
            "mcp_ready",
            "security",
            "approval_request",
        ):
            print(f"[{time.time() - t0:5.1f}s] {it.event}: {json.dumps(d)[:230]}")
        elif it.event == "citations":
            print(
                "CITATIONS:",
                [
                    (c["n"], c["path"], c["symbol"], f"{c['start_line']}-{c['end_line']}", (c["commit_sha"] or "")[:8])
                    for c in d["citations"]
                ],
            )
        elif it.event == "done":
            m = d.get("meta", {})
            print(
                f"DONE ok={d['ok']} total={m.get('timings_ms')} models={m.get('models')} answer_meta={m.get('answer')}"
            )
            u = m.get("usage") or {}
            print(f"USAGE tier={m.get('complexity')} calls={u.get('calls')} tokens={u.get('total_tokens')} by_tier={ {k: v['total_tokens'] for k, v in (u.get('by_tier') or {}).items()} }")
    print("\n--- ANSWER ---\n" + "".join(text)[:1800])


main()
