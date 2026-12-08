#!/usr/bin/env bash
# Start MCP server + backend API locally (needs `docker run -d -p 6333:6333 qdrant/qdrant`). Usage: source scripts/dev_env.sh && bash scripts/dev_up.sh
set -e
mkdir -p .devpilot_dev
bash scripts/dev_down.sh
setsid nohup .venv/bin/python -m mcp_server.server > .devpilot_dev/mcp.log 2>&1 & echo $! > .devpilot_dev/mcp.pid
setsid nohup .venv/bin/uvicorn backend.main:create_app --factory --port 8000 --log-level warning > .devpilot_dev/api.log 2>&1 & echo $! > .devpilot_dev/api.pid
for i in $(seq 1 60); do curl -sf localhost:8001/health >/dev/null && curl -sf localhost:8000/health >/dev/null && echo "up (api :8000, mcp :8001)" && exit 0; sleep 1; done
echo "failed to start; see .devpilot_dev/*.log"; exit 1
