#!/usr/bin/env bash
# Modes: api (FastAPI only), mcp (FastMCP only), all (default; HF Spaces single-container: MCP sidecar on loopback)
set -euo pipefail
MODE="${1:-all}"
if [ "${RUN_MIGRATIONS:-0}" = "1" ] && [ "$MODE" != "mcp" ]; then alembic upgrade head; fi
# Free mode: no external Qdrant configured -> run the bundled server on loopback (data under /data, ephemeral on free hosts).
if [ -z "${QDRANT_URL:-}" ] && [ "$MODE" != "mcp" ] && command -v qdrant >/dev/null; then
  mkdir -p /data/qdrant
  QDRANT__STORAGE__STORAGE_PATH=/data/qdrant QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__GRPC_PORT=0 \
    qdrant --config-path /qdrant/config/production.yaml >/tmp/qdrant.log 2>&1 &
  export QDRANT_URL=http://127.0.0.1:6333
  for _ in $(seq 1 30); do curl -sf "$QDRANT_URL/healthz" >/dev/null && break; sleep 1; done
fi
case "$MODE" in
  # One process: API + MCP + embedded Qdrant (no Docker, no sidecar). Embedded Qdrant allows a single process
  # per data path, so MCP is mounted inside the API at /mcp. Use this with SQLite behind a cloudflared tunnel.
  local)
    export QDRANT_URL="" MCP_MOUNT_IN_PROCESS=true MCP_SERVER_URL="http://127.0.0.1:${PORT:-8000}/mcp"
    exec uvicorn backend.main:create_app --factory --host 127.0.0.1 --port "${PORT:-8000}" ;;
  mcp) exec python -m mcp_server.server ;;
  api) exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" ;;
  all)
    MCP_HOST=127.0.0.1 python -m mcp_server.server &
    exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port "${PORT:-7860}" ;;
esac
