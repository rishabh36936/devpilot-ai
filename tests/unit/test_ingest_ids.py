"""Unit tests: chunk ID stability (spec 002, T004)."""

from __future__ import annotations

from backend.ingest.ids import chunk_id, content_hash


def test_same_bytes_same_hash():
    assert content_hash(b"hello") == content_hash(b"hello")


def test_different_bytes_different_hash():
    assert content_hash(b"hello") != content_hash(b"hello!")


def test_chunk_id_is_stable_across_calls():
    h = content_hash(b"doc")
    assert chunk_id(h, 0) == chunk_id(h, 0)


def test_chunk_id_changes_with_index_hash_or_chunker_version():
    h = content_hash(b"doc")
    assert chunk_id(h, 0) != chunk_id(h, 1)
    assert chunk_id(h, 0) != chunk_id(content_hash(b"other"), 0)
    assert chunk_id(h, 0, chunker_version=1) != chunk_id(h, 0, chunker_version=2)


def test_chunk_id_is_a_uuid_string():
    import uuid

    value = chunk_id(content_hash(b"doc"), 3)
    assert str(uuid.UUID(value)) == value
