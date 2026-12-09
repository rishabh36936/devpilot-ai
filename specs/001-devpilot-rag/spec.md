# Spec 001: Grounded engineering Q&A with tools (draft)

Written for: capstone reviewers and team members who must explain the system.

## Problem
Engineers ask questions about a codebase (or a knowledge base) and need answers they can check. A plain chatbot answers from training data. This system answers from indexed sources, cites them, and can call tools to act.

## Users
- A developer who pastes a GitHub repository URL, waits for indexing, and asks questions.
- A reviewer who checks that answers cite real sources and that unknowns are stated.

## User stories
1. **Index a source.** Given a public repository URL, the system fetches it and indexes its files. Re-indexing an unchanged commit changes nothing.
2. **Ask a question.** The user asks a question. The answer streams back with citations (repository, path, lines, commit).
3. **Stale index.** If the indexed commit is behind the branch head, the answer states the indexed commit and warns that it is stale.
4. **Insufficient evidence.** If retrieved chunks don't answer the question, the system says what is missing. It does not invent an answer.
5. **Tool use.** The model can call tools (for example, list CI runs or read a file) and uses their results in the answer.
6. **Access control.** Users only query repositories they have been granted access to.

## Functional requirements
- FR1: Ingestion chunks files (one chunk per function or method, plus module-level chunks). Chunk IDs are deterministic, so re-ingestion upserts.
- FR2: Retrieval combines dense and keyword search, reranks the results, and returns citations.
- FR3: Every citation in an answer must come from the retrieved set. Citations outside that set are removed and flagged.
- FR4: Tools are called only through the MCP server. Write tools are disabled by default.
- FR5: Secrets are never written to git, logs, or model prompts.

## Non-functional requirements
- Setup: a new user can run the app locally from the README in under ten minutes.
- Verification: lint, type checks and unit tests pass with the commands in the README.
- Privacy: retrieved text is treated as untrusted and wrapped before it reaches the model.

## Out of scope (for the capstone)
- Multi-tenant billing, write-back to GitHub, and production-scale indexing.

## Open decisions
- Knowledge base source: GitHub repositories only, or documents such as PDFs or Markdown manuals.
- Vector store: Qdrant (current) or pgvector.
- Chunking: symbol-based (current) or 300–800-token windows with overlap.
