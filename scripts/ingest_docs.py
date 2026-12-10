"""Ingest documents from a folder into the Chroma knowledge base. Safe to re-run.

Usage:
    python scripts/ingest_docs.py                 # ingests settings.docs_dir (default data/docs)
    python scripts/ingest_docs.py --dir path/to/folder

Exit code 1 if any file failed to parse or index.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from backend.core.config import Settings
from backend.docstore.qdrant_store import QdrantDocStore
from backend.ingest.pipeline import ingest_directory
from backend.rag.embeddings import build_dense


async def _run(directory: Path) -> int:
    settings = Settings()
    store = QdrantDocStore(settings.qdrant_docs_path, settings.docs_collection, settings.qdrant_docs_url)
    embedder = build_dense(settings)
    results = await ingest_directory(directory, store, embedder)

    if not results:
        print(f"No PDF, DOCX, MD, or TXT files found in {directory}")
        return 0
    for r in results:
        suffix = f" ({r.detail})" if r.detail else ""
        print(f"{r.status:<10} {r.file}  chunks={r.chunks}{suffix}")
    stats = store.stats()
    print(f"\nknowledge base: {stats.documents} documents, {stats.chunks} chunks")
    return 1 if any(r.status == "error" for r in results) else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, default=None, help="folder to ingest (default: settings.docs_dir)")
    args = parser.parse_args()
    directory = args.dir or Path(Settings().docs_dir)
    if not directory.is_dir():
        print(f"Folder not found: {directory}", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(asyncio.run(_run(directory)))


if __name__ == "__main__":
    main()
