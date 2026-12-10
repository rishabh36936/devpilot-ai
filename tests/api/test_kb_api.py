"""API tests for the knowledge-base routes (spec 002, slice 4). Real FastAPI app, temp store, fake models."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from backend.core.config import Settings
from backend.integrations.llm.base import LLMResponse
from backend.services.kb import build_kb, set_kb


class FakeEmbedder:
    dim = 16

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def _vec(self, text: str) -> list[float]:
        return [b / 255.0 + 0.01 for b in hashlib.sha256(text.encode()).digest()[: self.dim]]


class ScriptedLLM:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)

    async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        return LLMResponse(content=self.replies.pop(0))


@pytest.fixture
def kb(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        qdrant_docs_path=str(tmp_path / "chroma"), docs_dir=str(tmp_path / "docs"), docs_collection="api_test"
    )
    instance = build_kb(settings)
    instance._embedder = FakeEmbedder()
    instance._llm = ScriptedLLM("Refunds take 30 days [S1].")
    set_kb(instance)
    yield instance
    set_kb(None)


async def _token(client, login_as_fn, role: str) -> dict[str, str]:
    return await login_as_fn(client, f"{role.lower()}-kb@example.com", role=role)


@pytest.fixture
async def viewer(client, login_as):
    return await _token(client, login_as, "VIEWER")


@pytest.fixture
async def developer(client, login_as):
    return await _token(client, login_as, "DEVELOPER")


PREFIX = "/api/v1/kb"


async def test_routes_require_authentication(client, kb):
    r = await client.get(PREFIX + "/stats")
    assert r.status_code == 401


async def test_stats_starts_at_zero_from_real_store(client, kb, viewer):
    r = await client.get(PREFIX + "/stats", headers=viewer)
    assert r.status_code == 200
    assert r.json() == {"documents": 0, "chunks": 0}


async def test_upload_index_and_delete_round_trip(client, kb, viewer, developer):
    body = b"Refunds are processed within 30 days of the request."
    files = {"file": ("policy.md", body, "text/markdown")}
    r = await client.post(PREFIX + "/documents", files=files, headers=developer)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "indexed"
    assert r.json()["chunks"] == 1

    stats = (await client.get(PREFIX + "/stats", headers=viewer)).json()
    assert stats == {"documents": 1, "chunks": 1}

    listing = (await client.get(PREFIX + "/documents", headers=viewer)).json()
    assert listing["documents"][0]["file"] == "policy.md"
    assert listing["documents"][0]["on_disk"] is True

    deleted = await client.delete(PREFIX + "/documents/policy.md", headers=developer)
    assert deleted.status_code == 200
    assert (await client.get(PREFIX + "/stats", headers=viewer)).json() == {"documents": 0, "chunks": 0}


async def test_upload_rejects_unsupported_type(client, kb, developer):
    r = await client.post(
        PREFIX + "/documents", files={"file": ("tool.exe", b"x", "application/octet-stream")}, headers=developer
    )
    assert r.status_code == 415


async def test_upload_rejects_empty_file(client, kb, developer):
    r = await client.post(PREFIX + "/documents", files={"file": ("empty.txt", b"", "text/plain")}, headers=developer)
    assert r.status_code == 400


async def test_upload_of_unreadable_pdf_is_422_and_not_kept(client, kb, developer, tmp_path):
    r = await client.post(
        PREFIX + "/documents", files={"file": ("broken.pdf", b"not a pdf", "application/pdf")}, headers=developer
    )
    assert r.status_code == 422
    assert not (kb.docs_dir / "broken.pdf").exists()


async def test_viewer_cannot_upload(client, kb, viewer):
    r = await client.post(PREFIX + "/documents", files={"file": ("a.txt", b"hello", "text/plain")}, headers=viewer)
    assert r.status_code == 403


async def test_delete_unknown_document_is_404(client, kb, developer):
    r = await client.delete(PREFIX + "/documents/nothing.md", headers=developer)
    assert r.status_code == 404


def _parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((lines["event"], json.loads(lines["data"])))
    return events


async def _seed(client, developer):
    body = b"Refunds are processed within 30 days of the request."
    r = await client.post(
        PREFIX + "/documents", files={"file": ("policy.md", body, "text/markdown")}, headers=developer
    )
    assert r.status_code == 201, r.text


async def test_ask_streams_retrieval_then_answer_with_citation(client, kb, viewer, developer):
    await _seed(client, developer)
    r = await client.post(PREFIX + "/ask", json={"question": "How long do refunds take?"}, headers=viewer)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(r.text)
    names = [name for name, _ in events]
    assert names[0] == "retrieval"
    assert names[-1] == "final"
    retrieval = events[0][1]
    assert retrieval["grounded"] is True
    assert retrieval["hits"][0]["file"] == "policy.md"
    final = events[-1][1]
    assert final["status"] == "answered"
    assert final["citations"][0]["file"] == "policy.md"


async def test_ask_out_of_scope_is_not_found(client, kb, viewer):
    # The model is still consulted, because tool questions can be out of scope for documents.
    # It must answer with the not-found sentence, and the evidence rule enforces that too.
    kb._llm = ScriptedLLM("I couldn't find this in the knowledge base.")
    r = await client.post(PREFIX + "/ask", json={"question": "What is the capital of France?"}, headers=viewer)
    events = _parse_sse(r.text)
    final = events[-1][1]
    assert final["status"] == "not_found"
    assert final["text"] == "I couldn't find this in the knowledge base."


async def test_ask_records_history_and_history_endpoint_returns_it(client, kb, viewer):
    await client.post(PREFIX + "/ask", json={"question": "What is the capital of France?"}, headers=viewer)
    r = await client.get(PREFIX + "/history", headers=viewer)
    assert r.status_code == 200
    items = r.json()["items"]
    assert items[0]["question"] == "What is the capital of France?"
    assert items[0]["status"] == "not_found"


async def test_ask_validates_input(client, kb, viewer):
    assert (await client.post(PREFIX + "/ask", json={"question": ""}, headers=viewer)).status_code == 422
    too_long = "x" * 2001
    assert (await client.post(PREFIX + "/ask", json={"question": too_long}, headers=viewer)).status_code == 422


async def test_tools_endpoint_lists_all_four_tools(client, kb, viewer):
    r = await client.get(PREFIX + "/tools", headers=viewer)
    names = {t["name"] for t in r.json()["tools"]}
    assert names == {"read_document", "document_metadata", "calculator", "get_weather"}
