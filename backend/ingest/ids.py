"""Stable identifiers for documents and chunks.

A document's identity is the SHA-256 of its bytes. A chunk's identity is a UUID5 over
(content hash, chunk index, chunker version). The same bytes always produce the same chunk IDs, so
re-ingesting an unchanged file is an upsert on existing points and never creates duplicates. Changing
the chunker version intentionally produces new IDs.
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from backend.ingest.chunker import CHUNKER_VERSION

NAMESPACE = uuid.UUID("3b7e2c1a-5f4d-4a9e-9c10-d0c5a7e1f200")


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_file(path: Path) -> str:
    return content_hash(path.read_bytes())


def chunk_id(doc_hash: str, index: int, chunker_version: int = CHUNKER_VERSION) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{doc_hash}|{index}|{chunker_version}"))
