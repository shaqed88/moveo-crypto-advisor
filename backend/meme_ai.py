"""AI-generated meme of the day.

Inputs: today's top headline (already ranked for this user), the Fear & Greed Index, the 24h move of one of
the user's coins, and the user's investor type. Output: a blank template from meme_templates.json plus a
caption, as structured JSON:

    {template_id, top_text, bottom_text, why_picked, source_headline}

Chain: free OpenRouter model -> (Claude Haiku, only with CLAUDE_FALLBACK=1) -> deterministic caption
(each template has a fallback caption with {coin} {move} {fg} placeholders). The model only chooses among
6 pre-filtered templates, so it cannot point at an image that does not exist.

Cached in daily_memes once per user per day (prefs_hash: a changed quiz answer makes a new one), so repeat
dashboard loads cost nothing: one model call per user per day at most.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

import free_llm
from meme_service import INVESTOR_LABEL, public
from schemas import Preferences

logger = logging.getLogger("advisor.meme_ai")

CATALOG: dict[str, Any] = json.loads((Path(__file__).with_name("meme_templates.json")).read_text(encoding="utf-8"))
TEMPLATES: list[dict[str, Any]] = CATALOG["templates"]
BY_ID = {t["id"]: t for t in TEMPLATES}
MOODS = CATALOG["moods"]
LLM_TIMEOUT_S = float(os.getenv("MEME_LLM_TIMEOUT_S", "25"))
RULE_LABEL = "Rule-based caption (template fallback)"
MAX_LINE = 70

MEME_SYSTEM = (
    "You write ONE crypto meme caption: short, funny, kind, and true to the data you are given. "
    "Pick exactly one template_id from <templates>. top_text and bottom_text: max 8 words each, no hashtags, "
    "no emojis, no investment advice, no insults, never invent numbers (use only those in <data>). "
    "why_picked: one short sentence on why this meme fits this user today. "
    "source_headline: copy the headline you used, word for word (or an empty string if you used none).")


class AIMeme(BaseModel):
    template_id: str = Field(description="One id from <templates>")
    top_text: str = Field(description="Top caption, max 8 words")
    bottom_text: str = Field(description="Bottom caption, max 8 words")
    why_picked: str = Field(description="One short sentence")
    source_headline: str = Field(description="The headline used, verbatim, or empty")


# --- pure parts (unit-tested) --------------------------------------------------------------
def market_moods(fear_greed: int | None, move_pct: float | None, investor_type: str | None = None) -> list[str]:
    """Today's mood tags from the index and the coin's 24h move."""
    moods: list[str] = []
    fg, mv = fear_greed, move_pct
    if (fg is not None and fg <= 25) or (mv is not None and mv <= -5):
        moods.append("crash")
    if (fg is not None and fg >= 75) or (mv is not None and mv >= 8):
        moods.append("ath")
    if (fg is not None and fg >= 60) or (mv is not None and mv >= 4):
        moods.append("fomo")
    if mv is not None and abs(mv) < 1.5:
        moods.append("crab_sideways")
    if investor_type == "day_trader":
        moods.append("degen")
    return moods or ["neutral"]


def candidates(prefs: Preferences, moods: list[str], coin: str | None, day: str, n: int = 6) -> list[dict[str, Any]]:
    """The n best-fitting templates, deterministic for a given user/day (stable tie-break by hash)."""
    investor = INVESTOR_LABEL.get(prefs.investor_type or "")

    def score(t: dict[str, Any]) -> tuple[float, str]:
        s = 3.0 * len(set(t["moods"]) & set(moods))
        s += 2.0 if investor and investor in t["investor_types"] else 0.0
        s += 1.0 if coin and coin in t["coins"] else 0.0
        tie = hashlib.sha1(f"{day}:{prefs.investor_type}:{t['id']}".encode()).hexdigest()
        return s, tie

    return sorted(TEMPLATES, key=score, reverse=True)[:n]


def _clip(text: str) -> str:
    text = " ".join((text or "").split()).strip("\"' ")
    return text if len(text) <= MAX_LINE else text[: MAX_LINE - 1].rstrip() + "…"


def fill(pattern: str, ctx: dict[str, Any]) -> str:
    return _clip(pattern.format(coin=ctx["coin"], move=ctx["move_text"], fg=ctx["fg_text"]))


def context(prefs: Preferences, prices: dict[str, Any] | None, news: dict[str, Any] | None,
            fear_greed: Any) -> dict[str, Any]:
    coins = [c for c in (prices or {}).get("coins", []) if c.get("change_24h_pct") is not None]
    # the user's coin that moved most today is the funniest one to caption
    top = max(coins, key=lambda c: abs(c["change_24h_pct"]), default=None)
    coin = top["symbol"] if top else (prefs.interested_assets[0] if prefs.interested_assets else "BTC")
    if coin == "DeFi":
        coin = "ETH"
    move = top["change_24h_pct"] if top else None
    fg = getattr(fear_greed, "value", None)
    arts = (news or {}).get("articles") or []
    headline = arts[0] if arts else None
    return {
        "coin": coin, "move_pct": move, "move_text": f"{move:+.1f}%" if move is not None else "flat",
        "fear_greed": fg, "fg_text": str(fg) if fg is not None else "?",
        "fg_label": getattr(fear_greed, "classification", None),
        "headline": headline and {"title": headline["title"], "source": headline.get("source", "")},
        "investor": INVESTOR_LABEL.get(prefs.investor_type or "", "investor"),
        "moods": market_moods(fg, move, prefs.investor_type),
    }


def rule_meme(ctx: dict[str, Any], cands: list[dict[str, Any]]) -> AIMeme:
    t = cands[0]
    mood = next((m for m in ctx["moods"] if m in t["moods"]), ctx["moods"][0])
    return AIMeme(template_id=t["id"], top_text=fill(t["fallback_top"], ctx), bottom_text=fill(t["fallback_bottom"], ctx),
                  why_picked=f"Today's mood is {mood.replace('_', ' ')} and you're a {ctx['investor']}.",
                  source_headline="")


def validate(out: AIMeme, cands: list[dict[str, Any]]) -> AIMeme:
    """Reject anything the cards cannot show: an unknown template or empty captions."""
    if out.template_id not in {c["id"] for c in cands}:
        raise ValueError(f"template {out.template_id!r} is not one of the candidates")
    top, bottom = _clip(out.top_text), _clip(out.bottom_text)
    if not top and not bottom:
        raise ValueError("empty caption")
    return out.model_copy(update={"top_text": top, "bottom_text": bottom, "why_picked": _clip(out.why_picked)[:200],
                                  "source_headline": (out.source_headline or "")[:300]})


def prompt(ctx: dict[str, Any], cands: list[dict[str, Any]]) -> str:
    data = {"coin": ctx["coin"], "coin_24h_move": ctx["move_text"], "fear_greed_index": ctx["fear_greed"],
            "fear_greed_label": ctx["fg_label"], "investor_type": ctx["investor"], "moods_today": ctx["moods"],
            "top_headline": ctx["headline"]}
    tpl = [{"template_id": c["id"], "name": c["name"], "moods": c["moods"]} for c in cands]
    return f"<data>{json.dumps(data)}</data>\n<templates>{json.dumps(tpl)}</templates>"


# --- the chain -----------------------------------------------------------------------------
async def _llm(ctx: dict[str, Any], cands: list[dict[str, Any]]) -> tuple[AIMeme, str]:
    import agent  # lazy: the agent module is only needed when a model is asked

    clients = [agent._get_client()]
    if agent.is_free(clients[0]) and free_llm.claude_fallback_on():
        clients.append(agent._anthropic_client())
    last: Exception | None = None
    for client in clients:
        try:
            resp = await asyncio.wait_for(client.messages.parse(
                model=agent.MODEL, max_tokens=400, system=MEME_SYSTEM,
                messages=[{"role": "user", "content": prompt(ctx, cands)}], output_format=AIMeme), LLM_TIMEOUT_S)
            if resp.parsed_output is None:
                raise ValueError("no structured output")
            return validate(resp.parsed_output, cands), agent.model_label(client)
        except Exception as exc:  # noqa: BLE001 - next provider, then the template caption
            last = exc
            logger.warning("AI meme: %s", exc)
    raise RuntimeError(f"no model produced a usable meme: {last}")


def to_card(meme: AIMeme, ctx: dict[str, Any], day: str, model: str) -> dict[str, Any]:
    t = BY_ID[meme.template_id]
    card = {
        "id": f"ai-{day}-{t['id']}", "title": t["name"], "template_id": t["id"],
        "top_text": meme.top_text, "bottom_text": meme.bottom_text, "image_url": t["image_url"],
        "investor_types": t["investor_types"], "coins": [ctx["coin"]], "moods": t["moods"],
        "market_mood": ctx["moods"], "why_picked": meme.why_picked, "source_headline": meme.source_headline,
        "ai_generated": model != RULE_LABEL, "model": model, "day": day,
    }
    return public(card, meme.why_picked)


async def generate(prefs: Preferences, prices: dict[str, Any] | None, news: dict[str, Any] | None,
                   fear_greed: Any, day: str) -> dict[str, Any]:
    ctx = context(prefs, prices, news, fear_greed)
    cands = candidates(prefs, ctx["moods"], ctx["coin"], day)
    try:
        meme, model = await _llm(ctx, cands)
    except RuntimeError:
        meme, model = rule_meme(ctx, cands), RULE_LABEL
    return to_card(meme, ctx, day, model)
