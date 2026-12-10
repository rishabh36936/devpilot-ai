# Plan 002: Capstone upgrade of DevPilot AI

Spec: specs/002-platform-redesign-and-capstone/spec.md

## Decisions

| Area | Decision | Reason |
|---|---|---|
| Vector store | Chroma, persistent on disk | Embedded, so no server to expose through the tunnel and the 10-minute setup stays simple. Used for documents. Existing Qdrant stays for GitHub code until a migration task. |
| Embeddings | fastembed local ONNX model | No embedding API key; runs on the backend host. |
| Chunking | Token-based, 300 to 800 tokens with overlap; page-aware for PDF | Capstone requirement. Symbol chunking stays for GitHub code. |
| Chat model | Existing OpenRouter provider (`backend/integrations/llm/openrouter.py`), model from `LLM_MODEL` | Already configured with `OPENROUTER_API_KEY`, supports tools and streaming. No new key or dependency. Changed from Anthropic during slice 2; the brief does not require Claude. |
| Tools | calculator (AST-safe), read_document, document_metadata, weather (Open-Meteo, keyless) | Four tools; one external API as required. |
| Frontend | React + TypeScript + Vite; production build served by FastAPI | Premium UI. Streamlit retired after parity. |
| Auth | Existing OTP and admin login | Already built; required because the tunnel is public. |

## Architecture

    Browser (React build)
        | HTTPS through tunnel, authenticated
    FastAPI (backend host)
        |- ingestion:  parse -> chunk -> embed (fastembed) -> upsert (Chroma)
        |- retrieval:  query embedding -> top-k -> relevance gate -> not-found decision
        |- agent loop: Claude with tools; each call and result streamed as events
        |- tools:      calculator, read_document, document_metadata, weather
        |- existing:   GitHub indexing, LangGraph, auth, usage, history

## Module layout (additions)

    backend/ingest/       parsers (pdf, docx, md, txt), chunker, ids, pipeline
    backend/docstore/     Chroma persistent collection wrapper
    backend/retrieve/     top-k search, relevance threshold, not-found decision
    backend/tools/       registry, schemas, calculator, read_document, document_metadata, weather
    frontend/            React app (new), built to frontend/dist

## Build slices (each runs end to end before the next)

1. Ingest: parse, chunk, deterministic IDs, Chroma upsert, CLI ingest. Tests: chunk size and overlap, ID stability, ingest-twice no duplicates.
2. Retrieve and answer: top-k, relevance gate, grounded prompt, citations, exact not-found sentence. Tests: known-source retrieval, out-of-scope path.
3. Tools and agent loop: registry, four tools, event stream of tool calls. Tests: each tool unit test, forced failure.
4. API and streaming: upload, index status, documents CRUD, chat stream, auth on all data routes, rate and size limits. Tests: every endpoint, error cases, stream.
5. UI shell, then Chat, Knowledge Base, Overview. Real data only.
6. Responsive, error and empty states.
7. Automated test suite, then end-to-end browser testing at 375, 768, 1280, and 1920 px.
8. README, demo script, cheat sheet.

## Risks

- PDF page numbers depend on the parser; scanned PDFs are reported, not indexed.
- Tunnel URL changes need a config update; documented in the README.
- The uncommitted DevPilot constitution edit conflicts with document scope and must be reconciled first.
