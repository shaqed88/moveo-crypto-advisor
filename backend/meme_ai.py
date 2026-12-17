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
import re
import time
from pathlib import Path
from typing import Any

import httpx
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
    tpl = [{"template_id": c["id"], "name": c["name"], "moods": c["moods"] or "popular on imgflip today"}
           for c in cands]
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
    t = BY_ID.get(meme.template_id) or _LIVE_BY_ID[meme.template_id]
    card = {
        "id": f"ai-{day}-{t['id']}", "title": t["name"], "template_id": t["id"],
        "top_text": meme.top_text, "bottom_text": meme.bottom_text, "image_url": t["image_url"],
        "investor_types": t["investor_types"], "coins": [ctx["coin"]], "moods": t["moods"],
        "market_mood": ctx["moods"], "why_picked": meme.why_picked, "source_headline": meme.source_headline,
        "ai_generated": model != RULE_LABEL, "model": model, "day": day,
    }
    return public(card, meme.why_picked)


# --- imgflip live top-100 --------------------------------------------------------------------
# The free, keyless imgflip API lists today's 100 most popular blank templates. The model also gets a
# few of those, so the daily meme is not limited to our catalog. Only 2-box templates are kept (our
# captions are one line on top and one at the bottom), minus known split/side-by-side layouts where
# top/bottom text would cover the joke. If imgflip is down, the catalog alone is used.
IMGFLIP_URL = "https://api.imgflip.com/get_memes"
LIVE_TTL_S = 24 * 3600
LIVE_PICKS = int(os.getenv("MEME_LIVE_TEMPLATES", "4"))
SPLIT_LAYOUTS = {  # imgflip ids with 2 boxes whose text sits beside panels or in bubbles
    "181913649", "217743513", "252600902", "188390779", "438680", "224015000", "354700819", "247113703",
    "224514655", "129315248", "316466202", "110133729", "427308417", "177682295", "2oo7h0", "110163934",
    "1yxkcp", "91545132", "195389", "135678846", "101511", "155067746", "309668311", "342785297",
}
# Names we never show: tragedies, slurs or vulgar titles, and more split layouts (matched case-insensitively)
BLOCKED_NAMES = re.compile(
    r"9/11|bush|communis|politic|trump|biden|hitler|nazi|bitch|fuck|shit|ass\b|sex|nsfw|porn|kill|suicide|gun|bomb|terror|"
    r"drake|domino|undertaker|nut button|winnie|two buttons|two paths|button|vs\.?|panel", re.I)
BROKEN_FILES = {"2ybua0.png", "43a45p.png", "3qqcim.png", "46e43q.png"}  # imgflip answers 404 for these
_live: dict[str, Any] = {"at": 0.0, "items": [], "error": None}
_LIVE_BY_ID: dict[str, dict[str, Any]] = {}


def filter_live(memes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ours = {t["image_url"].rsplit("/", 1)[-1] for t in TEMPLATES}
    out = []
    for m in memes:
        url = m.get("url") or ""
        name, file = m.get("name") or "", url.rsplit("/", 1)[-1]
        if (m.get("box_count") != 2 or str(m.get("id")) in SPLIT_LAYOUTS or file in ours or file in BROKEN_FILES
                or BLOCKED_NAMES.search(name)
                or not url.startswith("https://i.imgflip.com/") or not url.endswith((".jpg", ".png"))):
            continue
        out.append({"id": f"imgflip-{m['id']}", "name": m["name"][:60], "image_url": url, "moods": [],
                    "investor_types": [], "coins": [], "live": True})
    return out


async def live_templates() -> list[dict[str, Any]]:
    if time.monotonic() - _live["at"] < LIVE_TTL_S and _live["items"]:
        return _live["items"]
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            resp = await client.get(IMGFLIP_URL, headers={"user-agent": "CryptoAdvisor/1.0"})
        data = resp.json()
        if not data.get("success"):
            raise ValueError("imgflip answered success=false")
        items = filter_live(data["data"]["memes"])
        _live.update(at=time.monotonic(), items=items, error=None)
        _LIVE_BY_ID.update({t["id"]: t for t in items})
    except Exception as exc:  # noqa: BLE001 - the catalog still works
        _live["error"] = str(exc)[:120]
        logger.warning("imgflip live templates unavailable: %s", exc)
    return _live["items"]


def live_picks(live: list[dict[str, Any]], prefs: Preferences, day: str, n: int = LIVE_PICKS) -> list[dict[str, Any]]:
    """A different handful of the popular templates each day (stable for a user within the day)."""
    key = lambda t: hashlib.sha1(f"{day}:{prefs.investor_type}:{t['id']}".encode()).hexdigest()  # noqa: E731
    return sorted(live, key=key)[:n]


async def generate(prefs: Preferences, prices: dict[str, Any] | None, news: dict[str, Any] | None,
                   fear_greed: Any, day: str) -> dict[str, Any]:
    ctx = context(prefs, prices, news, fear_greed)
    ours = candidates(prefs, ctx["moods"], ctx["coin"], day, n=4)
    cands = ours + live_picks(await live_templates(), prefs, day)
    try:
        meme, model = await _llm(ctx, cands)
    except RuntimeError:
        meme, model = rule_meme(ctx, ours), RULE_LABEL  # the fallback captions exist only for our catalog
    return to_card(meme, ctx, day, model)


# --- Remix: same template, new caption in a chosen tone ------------------------------------
TONES = {
    "analyst": ("a dry market analyst: precise, calm, cites the number",
                "{coin} {move} · Fear & Greed {fg}", "Volatility is the price of admission"),
    "degen": ("a crypto degen: hype, slang (ser, wagmi, ape), self-roasting about leverage",
              "{coin} {move}? Ser, that's a discount", "Max leverage, no stop loss, wagmi"),
    "sarcastic": ("deadpan sarcasm, dry and short",
                  "Oh great, {coin} {move}", "Totally saw that coming"),
}
REMIX_LLM_PER_DAY = int(os.getenv("MEME_REMIX_PER_DAY", "5"))  # per user: the free quota is 50/day in total
_remix_used: dict[tuple[int, str], int] = {}
_remix_cache: dict[tuple, tuple[str, str, str]] = {}


class RemixCaption(BaseModel):
    top_text: str = Field(description="Top caption, max 8 words")
    bottom_text: str = Field(description="Bottom caption, max 8 words")


def find_template(template_id: str) -> dict[str, Any] | None:
    """A catalog template, a live imgflip one, or a library meme ("lib:<id>") used as a template."""
    if template_id.startswith("lib:"):
        from meme_service import LIBRARY  # local: avoids a cycle at import time

        m = next((x for x in LIBRARY if x["id"] == template_id[4:]), None)
        return m and {"id": template_id, "name": m["title"], "image_url": m["image_url"], "moods": m.get("moods", []),
                      "investor_types": m["investor_types"], "coins": m["coins"]}
    return BY_ID.get(template_id) or _LIVE_BY_ID.get(template_id)


def rule_remix(tone: str, ctx: dict[str, Any]) -> tuple[str, str]:
    _, top, bottom = TONES[tone]
    return fill(top, ctx), fill(bottom, ctx)


async def _remix_llm(template: dict[str, Any], tone: str, ctx: dict[str, Any], before: tuple[str, str]) -> tuple[str, str, str]:
    import agent

    system = (f"Rewrite a crypto meme caption in the voice of {TONES[tone][0]}. Keep the same meme template and joke "
              "idea, change only the words. Max 8 words per line, no hashtags, no emojis, no investment advice, no "
              "insults, use only numbers given in <data>.")
    user = (f"<template>{template['name']}</template>\n<current>{json.dumps({'top_text': before[0], 'bottom_text': before[1]})}"
            f"</current>\n<data>{json.dumps({'coin': ctx['coin'], 'coin_24h_move': ctx['move_text'], 'fear_greed_index': ctx['fear_greed'], 'top_headline': ctx['headline']})}</data>")
    clients = [agent._get_client()]
    if agent.is_free(clients[0]) and free_llm.claude_fallback_on():
        clients.append(agent._anthropic_client())
    for client in clients:
        try:
            resp = await asyncio.wait_for(client.messages.parse(
                model=agent.MODEL, max_tokens=200, system=system, messages=[{"role": "user", "content": user}],
                output_format=RemixCaption), LLM_TIMEOUT_S)
            out = resp.parsed_output
            top, bottom = _clip(out.top_text), _clip(out.bottom_text)
            if top or bottom:
                return top, bottom, agent.model_label(client)
        except Exception as exc:  # noqa: BLE001 - next provider, then the tone template
            logger.warning("meme remix: %s", exc)
    raise RuntimeError("no model rewrote the caption")


async def remix(user_id: int, template: dict[str, Any], tone: str, ctx: dict[str, Any], before: tuple[str, str],
                day: str) -> dict[str, Any]:
    key = (user_id, day, template["id"], tone)
    if key in _remix_cache:
        top, bottom, model = _remix_cache[key]
        cached = True
    else:
        cached = False
        used = _remix_used.get((user_id, day), 0)
        top = bottom = model = None
        if used < REMIX_LLM_PER_DAY:
            _remix_used[(user_id, day)] = used + 1
            try:
                top, bottom, model = await _remix_llm(template, tone, ctx, before)
            except RuntimeError:
                pass
        if model is None:
            (top, bottom), model = rule_remix(tone, ctx), RULE_LABEL
        _remix_cache[key] = (top, bottom, model)
    digest = hashlib.sha1(f"{top}|{bottom}".encode()).hexdigest()[:8]
    card = {"id": f"remix-{template['id']}-{tone}-{digest}", "title": template["name"], "template_id": template["id"],
            "top_text": top, "bottom_text": bottom, "image_url": template["image_url"],
            "investor_types": template.get("investor_types", []), "coins": [ctx["coin"]], "moods": template.get("moods", []),
            "market_mood": ctx["moods"], "tone": tone, "remixed": True, "ai_generated": model != RULE_LABEL,
            "model": model, "day": day}
    return {**public(card, f"Remixed in a {tone} tone"), "cached": cached,
            "remixes_left_today": max(REMIX_LLM_PER_DAY - _remix_used.get((user_id, day), 0), 0)}
