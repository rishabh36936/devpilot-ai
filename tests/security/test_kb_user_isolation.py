"""Per-user isolation of knowledge-base documents (/kb/me). Real app, temp Qdrant store, deterministic fake embedder."""

from __future__ import annotations

import hashlib
import io

import pytest

from backend.core.config import Settings
from backend.services.kb import build_kb, set_kb


class FakeEmbedder:
    dim = 16

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def _vec(self, text: str) -> list[float]:
        return [b / 255.0 + 0.01 for b in hashlib.sha256(text.encode()).digest()[: self.dim]]


@pytest.fixture
def kb(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(qdrant_docs_path=str(tmp_path / "q"), docs_dir=str(tmp_path / "docs"), docs_collection="iso")
    instance = build_kb(settings)
    instance._embedder = FakeEmbedder()
    set_kb(instance)
    yield instance
    set_kb(None)


def _upload(client, headers, name: str, text: str):
    return client.post(
        "/api/v1/kb/me/documents",
        headers=headers,
        files={"file": (name, io.BytesIO(text.encode()), "text/markdown")},
    )


async def test_same_name_does_not_collide_and_lists_are_private(client, kb, login_as):
    alice = await login_as(client, "alice-kb@example.com", role="DEVELOPER")
    bob = await login_as(client, "bob-kb@example.com", role="DEVELOPER")
    a = await _upload(client, alice, "notes.md", "alice secret pricing plan for Q3")
    b = await _upload(client, bob, "notes.md", "bob grocery list and recipes")
    assert a.status_code == 201, a.text
    assert b.status_code == 201, b.text
    assert a.json()["status"] == "ready"
    assert b.json()["status"] == "ready"

    rows_a = (await client.get("/api/v1/kb/me/documents", headers=alice)).json()["documents"]
    rows_b = (await client.get("/api/v1/kb/me/documents", headers=bob)).json()["documents"]
    assert [r["id"] for r in rows_a] == [a.json()["id"]]
    assert [r["id"] for r in rows_b] == [b.json()["id"]]


async def test_other_users_document_is_404_for_retry_and_delete(client, kb, login_as):
    alice = await login_as(client, "alice-kb2@example.com", role="DEVELOPER")
    bob = await login_as(client, "bob-kb2@example.com", role="DEVELOPER")
    doc = (await _upload(client, alice, "plan.md", "roadmap for the alpha launch")).json()
    retry = await client.post(f"/api/v1/kb/me/documents/{doc['id']}/retry", headers=bob)
    delete = await client.delete(f"/api/v1/kb/me/documents/{doc['id']}", headers=bob)
    assert retry.status_code == 404
    assert delete.status_code == 404
    still = (await client.get("/api/v1/kb/me/documents", headers=alice)).json()["documents"]
    assert len(still) == 1


async def test_search_returns_only_the_callers_chunks(client, kb, login_as):
    alice = await login_as(client, "alice-kb3@example.com", role="DEVELOPER")
    bob = await login_as(client, "bob-kb3@example.com", role="DEVELOPER")
    await _upload(client, alice, "alice.md", "the unique codeword is ZEPHYRFOX")
    await _upload(client, bob, "bob.md", "bob has nothing about that")
    r = await client.post("/api/v1/kb/me/search", headers=bob, json={"query": "ZEPHYRFOX codeword", "k": 5})
    assert r.status_code == 200, r.text
    assert all(h["document"] == "bob.md" for h in r.json()["hits"])
    assert r.json()["documents_searched"] == 1


async def test_viewer_cannot_upload(client, kb, login_as):
    viewer = await login_as(client, "viewer-kb@example.com", role="VIEWER")
    r = await _upload(client, viewer, "x.md", "text")
    assert r.status_code == 403


async def test_legacy_shared_library_hides_user_keys(client, kb, login_as):
    alice = await login_as(client, "alice-kb4@example.com", role="DEVELOPER")
    await _upload(client, alice, "private.md", "private content")
    listed = (await client.get("/api/v1/kb/documents", headers=alice)).json()["documents"]
    assert all(not row["file"].startswith("user:") for row in listed)
    bad = await client.delete("/api/v1/kb/documents/user:x:private.md", headers=alice)
    assert bad.status_code == 400
