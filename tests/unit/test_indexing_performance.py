from __future__ import annotations

from typing import Any

from backend.rag.embeddings import FastEmbedDense
from backend.rag.store import UPSERT_BATCH_SIZE, VectorStore


class _FakeClient:
    def __init__(self) -> None:
        self.upserts: list[tuple[str, list[Any], bool]] = []
        self.deletes: list[tuple[str, Any, bool]] = []

    async def upsert(self, collection: str, points: list[Any], *, wait: bool) -> None:
        self.upserts.append((collection, points, wait))

    async def delete(self, collection: str, selector: Any, *, wait: bool) -> None:
        self.deletes.append((collection, selector, wait))


class _Vector:
    def tolist(self) -> list[float]:
        return [0.25, 0.75]


class _FakeDenseModel:
    def __init__(self) -> None:
        self.received_batch_size = 0

    def passage_embed(self, texts: list[str], *, batch_size: int):
        self.received_batch_size = batch_size
        return (_Vector() for _ in texts)


def _store(client: _FakeClient) -> VectorStore:
    store = VectorStore.__new__(VectorStore)
    store.collection = "test_collection"
    store.client = client
    store._ready = True
    return store


async def test_upsert_sends_fewer_large_batches() -> None:
    client = _FakeClient()
    store = _store(client)
    count = UPSERT_BATCH_SIZE + 3

    await store.upsert(
        [str(i) for i in range(count)],
        [[0.1, 0.2] for _ in range(count)],
        [([], []) for _ in range(count)],
        [{} for _ in range(count)],
    )

    assert [len(points) for _, points, _ in client.upserts] == [UPSERT_BATCH_SIZE, 3]
    assert all(wait for _, _, wait in client.upserts)


async def test_delete_files_uses_one_repo_branch_and_path_scoped_request() -> None:
    client = _FakeClient()
    store = _store(client)

    await store.delete_files("owner/repo", "main", ["b.py", "a.py", "b.py"])

    assert len(client.deletes) == 1
    collection, selector, wait = client.deletes[0]
    assert collection == "test_collection"
    assert wait is True
    conditions = selector.filter.must
    assert conditions[0].key == "repo" and conditions[0].match.value == "owner/repo"
    assert conditions[1].key == "branch" and conditions[1].match.value == "main"
    assert conditions[2].key == "path" and conditions[2].match.any == ["a.py", "b.py"]


async def test_delete_files_skips_empty_path_list() -> None:
    client = _FakeClient()
    store = _store(client)

    await store.delete_files("owner/repo", "main", [])

    assert client.deletes == []


def test_fastembed_dense_uses_configured_batch_size() -> None:
    dense = FastEmbedDense.__new__(FastEmbedDense)
    dense._m = _FakeDenseModel()
    dense.batch_size = 64

    assert dense._doc(["one", "two"]) == [[0.25, 0.75], [0.25, 0.75]]
    assert dense._m.received_batch_size == 64
