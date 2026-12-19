"""Daily Dashboard: the 4 personalized sections and the feedback loop.

  Market News      - live news (5 free RSS feeds),
                     ranked by the user's assets, static fallback if every feed is down
  Coin Prices      - CoinGecko /coins/markets for the user's assets (+ 7-day sparkline)
  AI Insight       - one short insight per user per day from a FREE model on OpenRouter,
                     falling back to Claude Haiku, then to a rule-based insight. Cached in the DB.
  Fun Crypto Meme  - curated memes.json, preferring the user's assets / investor type,
                     never repeating the one on screen, never a meme the user voted down

Votes on any section are stored in feedback_votes (see models.FeedbackVote).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

import news_aggregator
import recommender
import tools
from schemas import Preferences

logger = logging.getLogger("advisor.dashboard")

# Onboarding answer -> CoinGecko ids ("DeFi" is a theme, shown as two leading DeFi tokens)
ASSET_COINS: dict[str, list[str]] = {
    "BTC": ["bitcoin"], "ETH": ["ethereum"], "SOL": ["solana"], "BNB": ["binancecoin"],
    "XRP": ["ripple"], "ADA": ["cardano"], "DOGE": ["dogecoin"], "DeFi": ["uniswap", "aave"],
}
# Words that tie a headline to an asset
ASSET_KEYWORDS: dict[str, list[str]] = {
    "BTC": ["bitcoin", "btc"], "ETH": ["ethereum", "ether", "eth"], "SOL": ["solana", "sol"],
    "BNB": ["bnb", "binance coin", "bnb chain"], "XRP": ["xrp", "ripple"], "ADA": ["cardano", "ada"],
    "DOGE": ["dogecoin", "doge"], "DeFi": ["defi", "decentralized finance", "dex", "lending", "uniswap", "aave"],
}
INVESTOR_LABELS = {"hodler": "HODLer (long-term holder)", "day_trader": "Day Trader",
                   "swing_trader": "Swing Trader", "nft_collector": "NFT Collector"}

STATIC_NEWS = [  # used only when every live feed fails, clearly labelled in the UI
    {"title": "Bitcoin: A Peer-to-Peer Electronic Cash System (the original whitepaper)",
     "source": "bitcoin.org", "url": "https://bitcoin.org/bitcoin.pdf", "assets": ["BTC"],
     "summary": "The 9-page paper that started it all: how Bitcoin removes the need for a trusted middleman."},
    {"title": "What is Ethereum? An introduction to the world computer",
     "source": "ethereum.org", "url": "https://ethereum.org/en/what-is-ethereum/", "assets": ["ETH", "DeFi"],
     "summary": "Smart contracts, gas and why Ethereum hosts most of DeFi and NFTs."},
    {"title": "Dollar-cost averaging explained",
     "source": "Investopedia", "url": "https://www.investopedia.com/terms/d/dollarcostaveraging.asp",
     "assets": [], "summary": "Investing a fixed amount on a schedule to reduce the risk of bad timing."},
    {"title": "What is DeFi? Decentralized finance basics",
     "source": "ethereum.org", "url": "https://ethereum.org/en/defi/", "assets": ["DeFi"],
     "summary": "Lending, trading and saving without banks, and the smart-contract risks that come with it."},
]

MEMES: list[dict[str, Any]] = json.loads((Path(__file__).resolve().parent / "memes.json").read_text("utf-8"))["memes"]


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def item_key(text: str) -> str:
    """Short stable id for a long value (a news URL)."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def prefs_hash(prefs: Preferences) -> str:
    return item_key(prefs.model_dump_json())


def coin_ids(prefs: Preferences) -> list[str]:
    ids = [cid for asset in prefs.interested_assets for cid in ASSET_COINS[asset]]
    return list(dict.fromkeys(ids)) or ["bitcoin", "ethereum"]


# ---------------------------------------------------------------------------
# Coin prices
# ---------------------------------------------------------------------------
def _thin(points: list[float], n: int = 42) -> list[float]:
    if len(points) <= n:
        return points
    step = (len(points) - 1) / (n - 1)
    return [points[round(i * step)] for i in range(n)]


async def get_prices(prefs: Preferences) -> dict[str, Any]:
    ids = coin_ids(prefs)
    params = {"vs_currency": "usd", "ids": ",".join(sorted(ids)), "sparkline": "true",
              "price_change_percentage": "24h,7d"}
    rows = await tools._fetch(
        f"{tools.COINGECKO_BASE}/coins/markets",
        params,
        tools.PRICE_TTL,
        headers=tools._coingecko_headers(),
    )
    order = {cid: i for i, cid in enumerate(ids)}
    coins = [{
        "id": r["id"], "symbol": (r.get("symbol") or "").upper(), "name": r.get("name") or r["id"],
        "image": r.get("image"), "price_usd": r.get("current_price"),
        "change_24h_pct": r.get("price_change_percentage_24h_in_currency", r.get("price_change_percentage_24h")),
        "change_7d_pct": r.get("price_change_percentage_7d_in_currency"),
        "sparkline": _thin(((r.get("sparkline_in_7d") or {}).get("price")) or []),
    } for r in rows]
    coins.sort(key=lambda c: order.get(c["id"], 99))
    return {"coins": coins, "source": "CoinGecko /coins/markets",
            "fetched_at": tools.fetched_at(f"{tools.COINGECKO_BASE}/coins/markets", params)}


# ---------------------------------------------------------------------------
# News, ranked by the user's assets
# ---------------------------------------------------------------------------
def matched_assets(prefs: Preferences, *texts: str) -> list[str]:
    blob = " ".join(texts).lower()
    return [a for a in prefs.interested_assets
            if any(re.search(rf"\b{re.escape(w)}\b", blob) for w in ASSET_KEYWORDS[a])]


NEWS_CANDIDATES = 24  # the feed's newest stories the personal ranking chooses from


async def get_news(prefs: Preferences, limit: int = NEWS_CANDIDATES) -> dict[str, Any]:
    """Newest stories from all sources, those about my assets first. personalize_news() then
    re-ranks them with what the feedback engine learned and keeps the top few."""
    try:
        data = await news_aggregator.fetch_all()
        if not data["articles"]:
            raise tools.MarketDataError("empty feed")
        items = [{
            **news_aggregator.public(a),
            "assets": matched_assets(prefs, a["title"], a["summary"], a.get("categories", "")),
        } for a in data["articles"][:60]]
        # Articles about my assets first; inside each group the feed's newest-first order stays
        items.sort(key=lambda it: 0 if it["assets"] else 1)
        ok = [name for name, st in data["sources"].items() if st["ok"]]
        return {"articles": items[:limit], "source": " + ".join(ok) or "News feeds",
                "fetched_at": tools._now_iso(), "fallback": False}
    except tools.MarketDataError as exc:
        logger.warning("news fallback: %s", exc)
        wanted = set(prefs.interested_assets)
        items = sorted(STATIC_NEWS, key=lambda n: 0 if wanted & set(n["assets"]) else 1)
        return {"articles": [{**n, "id": item_key(n["url"]), "published_at": "", "sentiment": "Neutral",
                              "coins": n["assets"], "assets": [a for a in n["assets"] if a in wanted]}
                             for n in items[:limit]],
                "source": "Static fallback (live news feeds unreachable)", "fetched_at": tools._now_iso(),
                "fallback": True}


def personalize_news(news: dict[str, Any], affinity: dict[str, Any] | None, limit: int = 6,
                     rng: random.Random | None = None) -> dict[str, Any]:
    """Thompson-sampling re-rank of the candidates: about my assets gets a fixed head start,
    then what I voted up (coins, topics) rises and what I voted down sinks, with 15% exploration."""
    if not isinstance(news, dict) or "articles" not in news:
        return news
    ranked = recommender.rank(news["articles"], "news", affinity, rng,
                              prior_boost=lambda a: 0.35 if a.get("assets") else 0.0)
    return {**news, "articles": ranked[:limit], "ranking": "assets + learned affinity (Thompson sampling)"}


# ---------------------------------------------------------------------------
# Memes
# ---------------------------------------------------------------------------
def pick_meme(prefs: Preferences, exclude: str | None = None, downvoted: set[str] | frozenset = frozenset(),
              rng: random.Random | None = None, **kwargs: Any) -> dict[str, Any]:
    """Kept for callers of the first version: the logic now lives in meme_service.pick."""
    import meme_service

    return meme_service.pick(prefs, exclude_ids=[exclude] if exclude else [], downvoted=downvoted, rng=rng, **kwargs)


# ---------------------------------------------------------------------------
# AI Insight of the Day
# ---------------------------------------------------------------------------
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Free models come and go on OpenRouter, so send a list: OpenRouter tries them in order
# ("models" fallback routing). "openrouter/free" is their router to any free model that is up.
OPENROUTER_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_MODELS", "google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free,openrouter/free").split(",") if m.strip()]

INSIGHT_SYSTEM = (
    "You write the 'AI Insight of the Day' for a crypto dashboard. Write 3 or 4 short sentences, "
    "under 90 words, plain English, no markdown, no headings.\n"
    "- Speak to this investor type and these assets, using ONLY the numbers in <market>.\n"
    "- Give one practical, educational takeaway (a habit, a risk to watch, a concept to understand).\n"
    "- Never predict prices, never promise returns, never say buy or sell a specific coin.\n"
    "- Do not add a disclaimer; the app shows one."
)


def insight_context(prefs: Preferences, prices: dict[str, Any] | None, news: dict[str, Any] | None,
                    fear_greed: Any | None) -> str:
    lines = [f"Investor type: {INVESTOR_LABELS.get(prefs.investor_type or '', 'unknown')}",
             f"Interested in: {', '.join(prefs.interested_assets)}", "<market>"]
    for c in (prices or {}).get("coins", []):
        ch24, ch7 = c.get("change_24h_pct"), c.get("change_7d_pct")
        lines.append(f"{c['symbol']}: ${c['price_usd']:,} | 24h {ch24:+.1f}% | 7d {ch7:+.1f}%"
                     if None not in (c.get("price_usd"), ch24, ch7) else f"{c['symbol']}: price unavailable")
    if fear_greed is not None:
        lines.append(f"Fear & Greed Index: {fear_greed.value} ({fear_greed.classification})")
    for a in (news or {}).get("articles", [])[:3]:
        lines.append(f"Headline: {a['title']}")
    lines.append("</market>")
    return "\n".join(lines)


def _clean_insight(text: str) -> str:
    text = re.sub(r"[*#_`]+", "", text or "").strip()
    return text[:700]


async def _openrouter(context: str) -> tuple[str, str]:
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("no OPENROUTER_API_KEY")
    async with httpx.AsyncClient(timeout=25) as client:
        resp = await client.post(OPENROUTER_URL, headers={"Authorization": f"Bearer {key}"}, json={
            # Room for "thinking" models too: their reasoning tokens count against max_tokens
            "models": OPENROUTER_MODELS[:3], "max_tokens": 1500, "temperature": 0.6,
            "reasoning": {"effort": "low", "exclude": True},
            "messages": [{"role": "system", "content": INSIGHT_SYSTEM}, {"role": "user", "content": context}],
        })
        resp.raise_for_status()
        data = resp.json()
        message = data["choices"][0]["message"]
        # Some free models are "reasoning" models: the answer can arrive empty with the text in "reasoning"
        text = message.get("content") or ""
    # Label with the model that actually answered (free models are tagged ":free")
    return _clean_insight(text), f"OpenRouter · {data.get('model') or OPENROUTER_MODELS[0]} (free)"


async def _claude(context: str) -> tuple[str, str]:
    import free_llm

    if not free_llm.claude_fallback_on():
        raise RuntimeError("paid Claude backup is off (CLAUDE_FALLBACK=0): the app runs on free models only")
    import agent  # lazy: keeps this module importable without the chat agent

    resp = await agent._anthropic_client().messages.create(
        model=agent.MODEL, max_tokens=1500, system=INSIGHT_SYSTEM,
        messages=[{"role": "user", "content": context}], output_config={"effort": "low"},
    )
    text = "".join(b.text for b in resp.content if b.type == "text")
    return _clean_insight(text), f"Claude · {agent.MODEL}"


def rule_based_insight(prefs: Preferences, prices: dict[str, Any] | None, fear_greed: Any | None) -> str:
    """Deterministic last resort, still built from today's live numbers."""
    coins = [c for c in (prices or {}).get("coins", []) if c.get("change_7d_pct") is not None]
    parts = []
    if coins:
        best = max(coins, key=lambda c: c["change_7d_pct"])
        worst = min(coins, key=lambda c: c["change_7d_pct"])
        parts.append(f"Over the last 7 days {best['symbol']} moved {best['change_7d_pct']:+.1f}% "
                     f"and {worst['symbol']} {worst['change_7d_pct']:+.1f}% among the assets you follow.")
    if fear_greed is not None:
        parts.append(f"Market sentiment reads {fear_greed.value}/100 ({fear_greed.classification}).")
    tip = {
        "hodler": "As a long-term holder, a fixed DCA schedule and a written plan help you ignore daily noise.",
        "day_trader": "As a day trader, decide your stop-loss and position size before you enter, not after.",
        "swing_trader": "As a swing trader, check whether a move is backed by volume before acting on it.",
        "nft_collector": "As an NFT collector, look at real sales volume, not just the floor price.",
    }.get(prefs.investor_type or "", "Size every position so a 50% drop would not change your life.")
    parts.append(tip)
    return " ".join(parts)


# Seconds each provider gets before the next one is tried. Free models are slow, but generation
# usually starts in the background (login / quiz saved), so the free model gets the longer slot.
PROVIDER_TIMEOUT_S = {"_openrouter": 15.0, "_claude": 6.0}
RULE_BASED_LABEL = "Rule-based (no AI provider reachable)"

# Last failure per insight provider, shown in /api/system (status code + message, never the key)
PROVIDER_ERRORS: dict[str, str] = {}
# Last successful call per provider: {"model": ..., "seconds": ...}, also in /api/system
PROVIDER_LAST_OK: dict[str, dict[str, Any]] = {}


async def generate_insight(prefs: Preferences, prices: dict[str, Any] | None, news: dict[str, Any] | None,
                           fear_greed: Any | None) -> tuple[str, str]:
    """Free model first, then Claude Haiku, then rules. Returns (text, model label)."""
    context = insight_context(prefs, prices, news, fear_greed)
    for name in ("_openrouter", "_claude"):
        provider = globals()[name]  # looked up at call time, so tests can swap a provider in
        started = time.monotonic()
        try:
            # A hung free model must not keep the dashboard card spinning: give up and fall through
            text, model = await asyncio.wait_for(provider(context), PROVIDER_TIMEOUT_S[name])
            if len(text) >= 40:
                PROVIDER_LAST_OK[name.lstrip("_")] = {"model": model, "seconds": round(time.monotonic() - started, 1)}
                return text, model
            PROVIDER_ERRORS[name.lstrip("_")] = f"{model} returned too little text: {text[:120]!r}"
        except Exception as exc:  # noqa: BLE001 - any provider failure falls through to the next
            detail = str(exc) or type(exc).__name__  # TimeoutError has no message
            detail += f" after {time.monotonic() - started:.1f}s"
            if isinstance(exc, httpx.HTTPStatusError):  # e.g. 404 "no endpoints match your data policy"
                detail = f"HTTP {exc.response.status_code}: {exc.response.text[:300]}"
            PROVIDER_ERRORS[name.lstrip("_")] = detail
            logger.warning("insight provider %s failed: %s", name, detail)
    return rule_based_insight(prefs, prices, fear_greed), RULE_BASED_LABEL
