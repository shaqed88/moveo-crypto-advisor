"""Agent observability: the "How I got this" trace attached to chat answers and the daily insight.

A trace is a small JSON object, stored with the chat message (chat_messages.trace) and shown in a
collapsible DevTools-style panel. It says which model answered, which tools ran and how long each
took, the total latency, whether it came from a cache, and an estimated cost.
"""

from __future__ import annotations

from typing import Any

# Claude Haiku 5.5 list prices, USD per 1M tokens (only used when the opt-in paid backup answers)
HAIKU_IN_PER_M, HAIKU_OUT_PER_M = 0.10, 0.50


def model_tag(label: str | None) -> str:
    """A short machine tag from a human model label."""
    l = (label or "").lower()
    if "openrouter" in l or ":free" in l:
        return "openrouter:free"
    if "claude" in l or "haiku" in l:
        return "claude-haiku"
    return "rule-fallback"


def haiku_cost(input_tokens: int, output_tokens: int) -> float:
    return round(input_tokens / 1e6 * HAIKU_IN_PER_M + output_tokens / 1e6 * HAIKU_OUT_PER_M, 6)


def build(*, model_label: str | None, tools_called: list[dict[str, Any]] | None = None, total_latency_ms: int,
          cache_hit: bool = False, input_tokens: int = 0, output_tokens: int = 0) -> dict[str, Any]:
    tag = model_tag(model_label)
    cost = 0.0 if cache_hit or tag != "claude-haiku" else haiku_cost(input_tokens, output_tokens)
    return {
        "model_used": tag,
        "model_label": model_label or "Rule-based (no AI call)",
        "tools_called": tools_called or [],
        "total_latency_ms": int(total_latency_ms),
        "estimated_cost_usd": cost,
        "cache_hit": bool(cache_hit),
    }
