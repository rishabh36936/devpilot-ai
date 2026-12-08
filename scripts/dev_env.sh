# Source me: local dev env pointing at the docker qdrant + a dev sqlite db. Secrets are taken from your shell/gh, never written to disk.
export DEVPILOT_ENV=development AUTH_MODE=dev
export DEV_AUTH_SECRET=${DEV_AUTH_SECRET:-dev-only-secret-0123456789-abcdefghijkl}
export INTERNAL_SIGNING_KEY=${INTERNAL_SIGNING_KEY:-local-dev-internal-signing-key-0123456789abcd}
export DATABASE_URL=sqlite+aiosqlite:///$PWD/.devpilot_dev/dev.db
export QDRANT_URL=http://localhost:6333
export ADMIN_EMAILS=${ADMIN_EMAILS:-admin@example.com}
export GITHUB_TOKEN=${GITHUB_TOKEN:-$(gh auth token 2>/dev/null)}
export PYTHONPATH=$PWD
# Hosted embeddings via OpenRouter (fast indexing, ~$0.02/1M tokens). Separate collection: vector size differs from local BGE.
export EMBEDDING_PROVIDER=openrouter EMBEDDING_MODEL=openai/text-embedding-3-small EMBEDDING_DIM=1536 QDRANT_COLLECTION=devpilot_chunks_oai
export FRONTEND_AUTH_MODE=dev
