"""Document tools bound to the knowledge base: read_document and document_metadata.

Both read only from the Chroma store, never from the filesystem. An unknown file name returns an error
that lists the indexed files, so the model can correct itself.
"""

from __future__ import annotations

from typing import Any

from backend.docstore.qdrant_store import QdrantDocStore
from backend.tools.registry import ToolSpec

MAX_READ_CHARS = 4000


def _available(store: QdrantDocStore) -> str:
    names = [row["file"] for row in store.file_summaries()]
    return ", ".join(names) if names else "none (the knowledge base is empty)"


def build_document_tools(store: QdrantDocStore) -> list[ToolSpec]:
    def read_document(file: str, page: int | None = None) -> dict[str, Any]:
        chunks = store.chunks_for_file(file)
        if not chunks:
            raise ValueError("No indexed document named '" + file + "'. Indexed documents: " + _available(store))
        if page is not None:
            chunks = [c for c in chunks if c.page == page]
            if not chunks:
                raise ValueError("Document '" + file + "' has no page " + str(page) + " in the index.")
        text = "\n\n".join(c.text for c in chunks)
        return {
            "file": file,
            "page": page,
            "text": text[:MAX_READ_CHARS],
            "truncated": len(text) > MAX_READ_CHARS,
            "chunks": [c.chunk_index for c in chunks],
        }

    def document_metadata(file: str | None = None) -> dict[str, Any]:
        rows = store.file_summaries()
        if file is not None:
            rows = [r for r in rows if r["file"] == file]
            if not rows:
                raise ValueError("No indexed document named '" + file + "'. Indexed documents: " + _available(store))
        return {"documents": rows, "count": len(rows)}

    return [
        ToolSpec(
            name="read_document",
            description=(
                "Read the indexed text of one document, optionally one page. Use it when the user asks about "
                "a specific file or wants the full wording of a section."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Exact indexed file name, e.g. manual.pdf"},
                    "page": {"type": "integer", "description": "1-based page number (PDF only)"},
                },
                "required": ["file"],
            },
            fn=read_document,
        ),
        ToolSpec(
            name="document_metadata",
            description="List indexed documents with chunk and page counts. Pass a file name for one document.",
            parameters={
                "type": "object",
                "properties": {"file": {"type": "string", "description": "Optional exact file name"}},
            },
            fn=document_metadata,
        ),
    ]
