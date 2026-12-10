# Tasks 002: Capstone upgrade of DevPilot AI

Plan: specs/002-platform-redesign-and-capstone/plan.md. Format: [ID] [P] = parallel-safe. Each slice ends with a run and a commit.

## Slice 1: Ingest (FR-001 to FR-004)
- T001 Add dependencies (chromadb, fastembed, pypdf, python-docx, markdown-it-py) with a one-line reason each in pyproject.toml
- T002 [P] backend/ingest/parsers: PDF with page numbers, DOCX, MD, TXT; reject other types
- T003 [P] backend/ingest/chunker: token-based 300 to 800 with overlap; unit tests for size and overlap
- T004 backend/ingest/ids: uuid5 over (sha256, index, chunker version); unit tests for stability
- T005 backend/docstore: Chroma persistent collection, upsert, delete-by-document
- T006 backend/ingest/pipeline and scripts/ingest_docs.py: skip unchanged files; integration test, ingest twice, count unchanged
- T007 Run ingest on data/ and record counts

## Slice 2: Retrieve and answer (FR-005 to FR-007)
- T008 backend/retrieve: top-k, relevance threshold, not-found decision
- T009 Grounded prompt builder and citation mapper; citations restricted to retrieved set
- T010 Integration tests: 10 known questions cite correct file and page; 5 out-of-scope return the exact sentence

## Slice 3: Tools and agent loop (FR-008, FR-009)
- T011 backend/tools registry with typed schemas
- T012 [P] calculator (AST-safe, no eval), read_document, document_metadata, weather (Open-Meteo)
- T013 Agent loop emits tool_call and tool_result events; structured errors; one retry
- T014 Unit tests per tool, including failure cases

## Slice 4: API and streaming (FR-010 to FR-013)
- T015 Routes: upload, index status, list, re-index, delete documents, chat stream, tools list
- T016 Auth required on all data and tool routes; anonymous 401 tests
- T017 Upload size and request-rate limits; CORS for configured origins
- T018 API tests: every endpoint, error cases, stream events

## Slice 5: UI (FR-011 and user story 6)
- T019 Design tokens file and base theme (dark-first)
- T020 App shell: collapsible sidebar with tooltips, mobile drawer, routes
- T021 Chat: streaming, markdown, code copy, citations with source preview, tool cards, history
- T022 Knowledge Base: upload, progress, re-index, delete
- T023 Overview, Tools, History, Settings: real data only

## Slice 6: Polish and tests
- T024 Empty, loading, error, retry states everywhere
- T025 Browser tests at 375, 768, 1280, 1920 px; no horizontal overflow
- T026 Console and network check; confirm no key in the browser bundle

## Slice 7: Docs and demo
- T027 README: one command install, one command ingest, one command run; tunnel notes
- T028 Demo script (5 minutes) and Q&A cheat sheet
