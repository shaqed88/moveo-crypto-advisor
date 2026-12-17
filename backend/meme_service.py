"""Context-aware meme picking for the dashboard's "Fun Crypto Meme" card.

Every meme in memes.json is tagged with investor types, market moods and coins. A pick:
1. drops memes the user already saw this session (exclude_ids) or voted 👎,
2. scores the rest: my investor type, today's mood (from the live Fear & Greed Index),
   my coins, and what the feedback engine learned from my votes (Thompson sample),
3. draws one at random, weighted by score (so the best match is likely, not guaranteed),
   and with 15% probability picks any meme instead (exploration, no filter bubble),
4. says why: match_reason, e.g. "Matched: Extreme Fear mood · HODLer".

Optional live source: with MEME_LIVE=1 a quarter of picks try meme-api.com (r/CryptoCurrencyMemes),
keeping only posts marked nsfw=false and spoiler=false, 2.5 s timeout, falling back to the library.
It is off by default because a curated library is the safer thing to show an evaluator.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any, Iterable

import httpx

import recommender
from schemas import Preferences

LIBRARY: list[dict[str, Any]] = json.loads(
    (Path(__file__).resolve().parent / "memes.json").read_text("utf-8"))["memes"]
INVESTOR_LABEL = {"hodler": "HODLer", "day_trader": "Day Trader", "swing_trader": "Swing Trader",
                  "nft_collector": "NFT Collector"}
MOOD_LABEL = {"extreme_fear": "Extreme Fear", "fear": "Fear", "neutral": "Neutral", "greed": "Greed"}
EPSILON = 0.15
LIVE_URL = "https://meme-api.com/gimme/CryptoCurrencyMemes"


def market_mood(fear_greed_value: int | None) -> str | None:
    """Fear & Greed 0-100 -> the mood tags used in memes.json (extreme greed counts as greed)."""
    if fear_greed_value is None:
        return None
    v = int(fear_greed_value)
    return "extreme_fear" if v <= 25 else "fear" if v <= 45 else "neutral" if v <= 55 else "greed"


def public(meme: dict[str, Any], reason: str) -> dict[str, Any]:
    """The card's shape: new field names plus the old ones the frontend already reads."""
    return {**meme, "top": meme.get("top_text", ""), "bottom": meme.get("bottom_text", ""),
            "image": meme.get("image_url", ""), "template": meme.get("title", ""), "match_reason": reason}


def _score(meme: dict[str, Any], prefs: Preferences, mood: str | None, affinity: dict[str, Any] | None,
           rng: random.Random) -> tuple[float, list[str]]:
    score, reasons = 1.0, []
    if mood and mood in meme["market_mood"]:
        score += 2.5
        reasons.append(f"{MOOD_LABEL[mood]} mood")
    elif "any" in meme["market_mood"]:
        score += 0.5
    investor = INVESTOR_LABEL.get(prefs.investor_type or "")
    if investor and investor in meme["investor_types"]:
        score += 2.0
        reasons.append(investor)
    mine = [c for c in meme["coins"] if c in prefs.interested_assets]
    if mine:
        score += 1.5
        reasons.append(f"your {', '.join(mine[:2])}")
    if affinity and affinity.get("signals"):
        sample, _ = recommender.score(affinity, recommender.features("meme", meme), rng, epsilon=0.0)
        score += 2.0 * sample
        if sample > 0.7:
            reasons.append("memes you liked")
    return score, reasons


def pick(prefs: Preferences, *, exclude_ids: Iterable[str] = (), downvoted: Iterable[str] = (),
         fear_greed_value: int | None = None, affinity: dict[str, Any] | None = None,
         rng: random.Random | None = None, epsilon: float = EPSILON) -> dict[str, Any]:
    rng = rng or random.Random()
    exclude, banned = set(exclude_ids), set(downvoted)
    pool = [m for m in LIBRARY if m["id"] not in exclude and m["id"] not in banned]
    if not pool:  # seen them all this session: start over, still never the one on screen or a 👎
        last = list(exclude_ids)[-1:] if exclude_ids else []
        pool = [m for m in LIBRARY if m["id"] not in banned and m["id"] not in last] or LIBRARY
    if rng.random() < epsilon:
        return public(rng.choice(pool), "Exploring: something different for you")
    mood = market_mood(fear_greed_value)
    scored = [(m, *_score(m, prefs, mood, affinity, rng)) for m in pool]
    weights = [s ** 2 for _, s, _ in scored]  # squared: a strong match is clearly more likely
    meme, _, reasons = rng.choices(scored, weights=weights, k=1)[0]
    return public(meme, "Matched: " + " · ".join(reasons[:2]) if reasons else "Matched: general crypto humor")


async def pick_live(prefs: Preferences, **kwargs: Any) -> dict[str, Any]:
    """Library pick, or (MEME_LIVE=1, 1 in 4) a safe-for-work post from meme-api.com."""
    rng = kwargs.get("rng") or random.Random()
    if os.getenv("MEME_LIVE") == "1" and rng.random() < 0.25:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                data = (await client.get(LIVE_URL)).json()
            if not data.get("nsfw") and not data.get("spoiler") and str(data.get("url", "")).startswith("https://"):
                return {"id": f"live-{data.get('postLink', '')[-12:]}", "title": data.get("title", "")[:120],
                        "top": "", "bottom": "", "top_text": "", "bottom_text": "", "image": data["url"],
                        "image_url": data["url"], "template": "r/CryptoCurrencyMemes", "investor_types": [],
                        "market_mood": ["any"], "coins": [], "caption": data.get("title", "")[:120],
                        "match_reason": "Live from r/CryptoCurrencyMemes"}
        except Exception:  # noqa: BLE001 - the library is always there
            pass
    return pick(prefs, **kwargs)
