from __future__ import annotations

from backend.agents.synthesizer import strip_reasoning
from backend.core.config import Settings
from backend.integrations.llm.openrouter import OpenRouterProvider


def _settings() -> Settings:
    return Settings(
        devpilot_env="test",
        auth_mode="dev",
        dev_auth_secret="x" * 40,
        openrouter_api_key="sk-or-v1-" + "a" * 30,
        llm_model="m/primary:free",
        llm_fallback_models="",
        _env_file=None,
    )


def test_parse_uses_message_content_and_ignores_reasoning_field():
    body = {
        "model": "m/primary:free",
        "choices": [
            {
                "message": {
                    "content": "Retrieval-augmented generation combines retrieval with generation.",
                    "reasoning": "We need to answer what RAG is. Plan: define it, then explain.",
                },
                "finish_reason": "stop",
            }
        ],
    }
    r = OpenRouterProvider._parse(body, "m/primary:free", 1)
    assert r.content == "Retrieval-augmented generation combines retrieval with generation."
    assert "We need to answer" not in r.content


def test_strip_reasoning_removes_think_block_and_keeps_answer():
    raw = "<think>We need to answer... plan the reply.</think>\nRetrieval-augmented generation (RAG) pairs a retriever with an LLM."
    out = strip_reasoning(raw)
    assert out == "Retrieval-augmented generation (RAG) pairs a retriever with an LLM."
    assert "We need to answer" not in out


def test_strip_reasoning_drops_unclosed_leading_tag():
    out = strip_reasoning("<think>We need to answer this question first")
    assert out == ""


def test_strip_reasoning_leaves_plain_answer_unchanged():
    text = "RAG retrieves documents and feeds them to a model [1]."
    assert strip_reasoning(text) == text
