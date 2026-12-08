#!/usr/bin/env bash
# Stop dev servers started by dev_up.sh (PID files; no pattern-matching kills).
for f in .devpilot_dev/api.pid .devpilot_dev/mcp.pid; do
  [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; rm -f "$f"
done
exit 0
