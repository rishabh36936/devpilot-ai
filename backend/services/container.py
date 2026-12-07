"""Lazy service container: owns long-lived clients (LLM, Qdrant, embedder, GitHub)."""

from __future__ import annotations


async def component_health() -> dict[str, str]:
    return {}


async def shutdown_container() -> None:
    return None
