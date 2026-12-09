# DevPilot AI Constitution (draft)

Written for: the capstone reviewers and the team members who must explain any part of the codebase.

## Principles
1. **Grounded answers.** Every answer about a knowledge base must cite the chunks it used. If the evidence is missing, the system says what is missing instead of guessing.
2. **Repeatable ingestion.** Re-running ingestion never duplicates data. Chunk IDs are deterministic and writes are upserts.
3. **Tools act only through a defined interface.** The model calls tools via MCP. Write actions are off by default and need explicit approval.
4. **Secrets stay out of git and out of the model context.** Keys live in environment variables or the hosting dashboard. Logs and retrieved text are redacted.
5. **Small verified slices.** Each change runs end to end before the next one starts. A failure that repeats twice is a stop-and-ask event.
6. **Runnable from the README.** A new user can clone the repo and run it locally in under ten minutes.

## Constraints
- Python 3.12, FastAPI backend, Streamlit frontend, MCP tool server.
- Vector store and embedding choices are recorded in `plan.md`. They are not changed silently.

## Open decisions (pending instructor confirmation)
- Stack: Qdrant vs pgvector (the guide lists pgvector, Chroma, or a Spring AI-supported store).
- Knowledge base: GitHub repositories only, or a document source such as PDFs or Markdown manuals.
- Chunking: symbol-based (current) vs fixed 300–800-token windows with overlap.
