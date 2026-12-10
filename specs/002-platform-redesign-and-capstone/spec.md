# Spec 002: Capstone upgrade of DevPilot AI (documents, tools, premium UI)

**Status**: Draft for review, no code yet
**Branch**: feature/docpilot
**Predecessor**: specs/001-devpilot-rag (GitHub repository Q&A on Qdrant with Streamlit)

Written for: capstone reviewers and team members who must explain the system.

## Problem

DevPilot AI answers questions about GitHub repositories. The capstone brief asks for a grounded RAG assistant over the user's own documents (PDF, DOCX, Markdown, TXT). It needs citations, real tools that the model chooses to call, a graceful not-found answer, and a premium developer-product UI. This spec extends DevPilot to meet that brief. GitHub repositories stay supported. Uploaded documents are added beside them.

## Deployment context

The backend runs on the team's machine and is published through a tunnel. The spec depends on these consequences:

- The vector store (Chroma, on disk) and uploaded files live on the backend host. No separate database server is exposed.
- The backend is reachable from the public internet. Every data and tool endpoint requires an authenticated session. Anonymous access is limited to health checks and the login flow.
- The tunnel URL can change on restart. The frontend reads the backend base URL from configuration, not from code.
- Upload size and request rate limits are enforced on the backend, because the tunnel exposes it.
- The local-only path (no tunnel) keeps working for the 10-minute README setup.

## Users

- Team member or demo presenter: uploads documents, indexes them, asks questions, and shows citations and tool calls.
- Reviewer: checks that answers are grounded, that unknowns are stated, and that tool calls are visible and correct.

## User stories (priority order, each independently testable)

1. **Index documents (P1).** Upload or place PDF, DOCX, MD, or TXT files. The system parses, chunks (300 to 800 tokens, with overlap), embeds, and stores them. Progress is visible per file. Re-running indexing on unchanged files changes nothing.
   Test: upload a 20-page PDF, see chunk count and status, re-ingest, and confirm the count is unchanged.
2. **Grounded answers with citations (P1).** Ask a question the documents answer. The answer cites file, page (where the format has pages), and chunk. Each citation opens a source preview with the chunk text.
   Test: ask a question whose answer sits on a known page, and check the citation points there.
3. **Not-found behaviour (P1).** If retrieval finds nothing relevant, the answer is exactly "I couldn't find this in the knowledge base." No model guess.
   Test: ask an out-of-scope question and confirm the exact sentence and no citations.
4. **Tools chosen by the model (P2).** The model calls a calculator, a document reader (read a named file or page range), a document-metadata lookup, and one external API (weather). Each call appears as a visible card with input, output or error, and duration.
   Test: natural-language prompts that need each tool; a forced tool failure shows an error card and a recovery message.
5. **Weak or failed answers (P2).** Low retrieval scores show a low-confidence label. Backend or model errors show a retry action. The chat never hangs silently.
6. **Premium UI (P2).** Dark-first design system, collapsible sidebar with tooltips, views Overview, Chat, Knowledge Base, Tools, History, Settings. Streaming answers, markdown, highlighted code with copy button, follow-up suggestions, mobile drawer. Layout checked at 375, 768, 1280, and 1920 px.
7. **Access control (P1, tunnel requirement).** Unauthenticated calls to data or tool endpoints return 401. Upload size and request rate limits return clear errors.

## Functional requirements

- FR-001: Parse PDF (with page numbers), DOCX, MD, and TXT. Reject other types with a clear error.
- FR-002: Chunk each document into 300 to 800 tokens with overlap. Never send a whole document to the model.
- FR-003: Chunk IDs are deterministic (uuid5 over file content hash, chunk index, chunker version). Indexing is an upsert.
- FR-004: Store embeddings and metadata (file, page, chunk index, content hash) in Chroma, persisted on disk.
- FR-005: Retrieve top-k chunks per question and place only those in the prompt.
- FR-006: Cite every factual claim with file, page where available, and chunk ID. Citations must come from the retrieved set.
- FR-007: Return the exact not-found sentence when no retrieved chunk passes the relevance threshold.
- FR-008: Tools are registered in one module with typed schemas. The model decides when to call them. Each call and result is streamed to the UI.
- FR-009: Tool failures return a structured error to the model and to the UI. The model may retry once.
- FR-010: Re-indexing and deleting a document are available from the Knowledge Base view. Deleting removes its chunks.
- FR-011: Every dashboard number comes from a backend endpoint.
- FR-012: All data and tool endpoints require authentication. Keys are read only by the backend and never sent to the browser.
- FR-013: The backend base URL is configuration. CORS allows the configured frontend origin and the tunnel origin.

## Success criteria

- SC-001: Ingesting the same folder twice leaves the chunk count unchanged (automated integration test).
- SC-002: On a fixed set of 10 known questions, at least 9 return an answer whose top citation is the correct file and page.
- SC-003: On 5 out-of-scope questions, 5 return the exact not-found sentence.
- SC-004: Each tool is triggered by a natural-language prompt and its card shows input, output, and duration. One forced failure is handled.
- SC-005: No horizontal overflow and the input stays reachable at 375, 768, 1280, and 1920 px.
- SC-006: A stranger completes clone, install, ingest, and run in under 10 minutes using only the README.

## Edge cases

- Scanned PDF with no text layer: reported as "no extractable text" for that file, not silently empty.
- Very long question or empty input: input is trimmed and bounded; empty input is not sent.
- Same file uploaded twice: deduplicated by content hash.
- File changed on disk: new hash, old chunks replaced, not duplicated.
- Tunnel drops mid-stream: the UI shows an error state with retry.
- Tool timeout (weather API down): structured error card; the answer says the data was unavailable.

## Assumptions and open items

- Embeddings use a local model via fastembed, so no embedding API key is required. The chosen model is confirmed in plan.md.
- Chat model: the existing OpenRouter provider, using the `OPENROUTER_API_KEY` already in the backend `.env`.
- Auth reuses the existing OTP and admin login in the backend.
- Open: the uncommitted DevPilot constitution edit still says document ingestion is out of scope. That conflicts with this spec and must be reconciled before merge.
