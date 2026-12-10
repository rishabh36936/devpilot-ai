"""Unit tests: calculator, tool registry, document tools, weather tool (spec 002, slice 3)."""

from __future__ import annotations

import httpx
import pytest

from backend.docstore.qdrant_store import ChunkRecord, QdrantDocStore
from backend.tools.calculator import calculate
from backend.tools.documents import build_document_tools
from backend.tools.registry import ToolRegistry, ToolSpec
from backend.tools.weather import get_weather


@pytest.mark.parametrize(
    ("expr", "value"),
    [("2+3*4", 14), ("(1500*0.15)", 225.0), ("2**10", 1024), ("7//2", 3), ("-3+10", 7)],
)
def test_calculator_evaluates_arithmetic(expr, value):
    assert calculate(expr)["result"] == value


@pytest.mark.parametrize(
    ("expr", "message"),
    [
        ('__import__("os")', "unsupported"),
        ("1/0", "division by zero"),
        ("2**99999", "too large"),
        ("abc", "unsupported"),
        ("", "non-empty"),
    ],
)
def test_calculator_rejects_unsafe_or_invalid(expr, message):
    with pytest.raises(ValueError, match=message):
        calculate(expr)


async def test_registry_unknown_tool_is_structured_error():
    result = await ToolRegistry().execute("nope", {})
    assert not result.ok
    assert "Unknown tool" in result.error


async def test_registry_bad_arguments_are_structured_error():
    registry = ToolRegistry()
    registry.register(ToolSpec(name="add", description="", parameters={}, fn=lambda a, b: a + b))
    result = await registry.execute("add", {"a": 1})
    assert not result.ok
    assert result.error.startswith("Invalid arguments")


async def test_registry_tool_exception_is_structured_error():
    def boom():
        raise RuntimeError("backend down")

    registry = ToolRegistry()
    registry.register(ToolSpec(name="boom", description="", parameters={}, fn=boom))
    result = await registry.execute("boom", {})
    assert not result.ok
    assert "RuntimeError" in result.error
    assert "backend down" in result.error


async def test_registry_success_records_duration_and_output():
    registry = ToolRegistry()
    registry.register(ToolSpec(name="echo", description="", parameters={}, fn=lambda x: {"x": x}))
    result = await registry.execute("echo", {"x": 5})
    assert result.ok
    assert result.output == {"x": 5}
    assert result.duration_ms >= 0


def _store(tmp_path) -> QdrantDocStore:
    store = QdrantDocStore(tmp_path / "chroma", collection="tools_test")
    store.upsert(
        [
            ChunkRecord(
                id="00000000-0000-4000-8000-000000000001",
                text="Intro text.",
                embedding=[1.0, 0.0, 0.0, 0.0],
                file="guide.pdf",
                doc_hash="h1",
                page=1,
                chunk_index=0,
            ),
            ChunkRecord(
                id="00000000-0000-4000-8000-000000000002",
                text="Page two text.",
                embedding=[0.0, 1.0, 0.0, 0.0],
                file="guide.pdf",
                doc_hash="h1",
                page=2,
                chunk_index=1,
            ),
            ChunkRecord(
                id="00000000-0000-4000-8000-000000000003",
                text="Plain notes.",
                embedding=[0.0, 0.0, 1.0, 0.0],
                file="notes.md",
                doc_hash="h2",
                page=0,
                chunk_index=0,
            ),
        ]
    )
    return store


def _tool(store, name):
    return next(t for t in build_document_tools(store) if t.name == name).fn


def test_read_document_returns_full_text_in_order(tmp_path):
    out = _tool(_store(tmp_path), "read_document")(file="guide.pdf")
    assert out["text"] == "Intro text.\n\nPage two text."
    assert out["chunks"] == [0, 1]


def test_read_document_page_filter(tmp_path):
    out = _tool(_store(tmp_path), "read_document")(file="guide.pdf", page=2)
    assert out["text"] == "Page two text."


def test_read_document_unknown_file_lists_available(tmp_path):
    with pytest.raises(ValueError, match="guide.pdf, notes.md"):
        _tool(_store(tmp_path), "read_document")(file="missing.pdf")


def test_read_document_missing_page_is_clear(tmp_path):
    with pytest.raises(ValueError, match="no page 9"):
        _tool(_store(tmp_path), "read_document")(file="guide.pdf", page=9)


def test_document_metadata_counts(tmp_path):
    out = _tool(_store(tmp_path), "document_metadata")()
    rows = {r["file"]: r for r in out["documents"]}
    assert out["count"] == 2
    assert rows["guide.pdf"]["chunks"] == 2
    assert rows["guide.pdf"]["pages"] == 2
    assert rows["notes.md"]["pages"] == 0


def _weather_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_weather_success_shape():
    def handler(request: httpx.Request) -> httpx.Response:
        if "geocoding" in request.url.host:
            return httpx.Response(
                200, json={"results": [{"name": "Berlin", "country": "Germany", "latitude": 52.5, "longitude": 13.4}]}
            )
        return httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": 7.2,
                    "relative_humidity_2m": 89,
                    "wind_speed_10m": 14.7,
                    "weather_code": 61,
                    "time": "2026-12-10T09:30",
                }
            },
        )

    out = await get_weather("Berlin", client=_weather_client(handler))
    assert out["place"] == "Berlin"
    assert out["conditions"] == "light rain"
    assert out["temperature_c"] == 7.2


async def test_weather_unknown_place_is_value_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    with pytest.raises(ValueError, match="No place found"):
        await get_weather("Nowhere", client=_weather_client(handler))


async def test_weather_network_failure_is_runtime_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(RuntimeError, match="unavailable"):
        await get_weather("Berlin", client=_weather_client(handler))


async def test_weather_empty_city_is_rejected():
    with pytest.raises(ValueError, match="non-empty"):
        await get_weather("  ")
