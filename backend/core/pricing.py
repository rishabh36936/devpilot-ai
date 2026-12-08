"""Token pricing + model tiers. Prices are USD per 1M tokens (input, output) and are ESTIMATES for the usage dashboard.

`:free` models cost 0. `reference` is what the same tokens would cost on a typical flagship model, used to show
the savings from running on free/fast tiers (clearly labelled as an estimate in the UI).
"""

from __future__ import annotations

from backend.core.config import Settings

PRICES: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-20b": (0.03, 0.13),
    "qwen/qwen3.7-flash": (0.03, 0.13),
    "mistralai/mistral-nemo": (0.029, 0.03),
    "deepseek/deepseek-v4.1-flash-1017": (0.02, 0.20),
}
REFERENCE_FLAGSHIP = (3.0, 15.0)  # illustrative flagship pricing for the "would have cost" comparison


def price_of(model: str) -> tuple[float, float]:
    if model.endswith(":free"):
        return (0.0, 0.0)
    return PRICES.get(model, (0.0, 0.0))


def cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    pi, po = price_of(model)
    return (prompt_tokens * pi + completion_tokens * po) / 1_000_000


def reference_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    pi, po = REFERENCE_FLAGSHIP
    return (prompt_tokens * pi + completion_tokens * po) / 1_000_000


def tier_of(model: str, settings: Settings) -> str:
    return "fast" if model == settings.llm_fast_model else "standard"
