# One image, three entrypoints (backend / mcp / frontend). Python 3.12 pinned.
FROM qdrant/qdrant:latest AS qdrant
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed_cache HF_HOME=/opt/hf_cache
RUN apt-get update && apt-get install -y --no-install-recommends git curl libunwind8 && rm -rf /var/lib/apt/lists/*
# Free vector DB: Qdrant server binary as an in-container sidecar (no external account needed).
COPY --from=qdrant /qdrant/qdrant /usr/local/bin/qdrant
COPY --from=qdrant /qdrant/config /qdrant/config
WORKDIR /app
COPY pyproject.toml README.md ./
COPY backend ./backend
COPY mcp_server ./mcp_server
COPY frontend ./frontend
COPY infrastructure ./infrastructure
COPY alembic.ini ./
COPY scripts ./scripts
RUN pip install .
# Pre-download ONNX models so cold starts on free hosts do not need the network.
RUN DEVPILOT_ENV=test AUTH_MODE=dev DEV_AUTH_SECRET=build-time-only-not-a-secret-0123456789 python scripts/prefetch_models.py || echo "model prefetch skipped (will download on first use)"
RUN useradd -m -u 1000 app && mkdir -p /data && chown -R app /app /data /opt
USER app
ENV HOME=/home/app
EXPOSE 8000 8001 8501 7860
CMD ["bash", "scripts/start_backend.sh"]
