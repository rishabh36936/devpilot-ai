#!/usr/bin/env bash
# Modes: api (FastAPI only), mcp (FastMCP only), all (default; HF Spaces single-container: MCP sidecar on loopback)
set -euo pipefail
MODE="${1:-all}"
if [ "${RUN_MIGRATIONS:-0}" = "1" ] && [ "$MODE" != "mcp" ]; then alembic upgrade head; fi
case "$MODE" in
  mcp) exec python -m mcp_server.server ;;
  api) exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" ;;
  all)
    MCP_HOST=127.0.0.1 python -m mcp_server.server &
    exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port "${PORT:-7860}" ;;
esac
