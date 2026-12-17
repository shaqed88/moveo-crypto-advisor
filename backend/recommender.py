"""Online feedback learning: a per-user Beta-Bernoulli contextual bandit.

Every 👍 / 👎 on the dashboard is a reward signal. Each *arm* is one feature of what the
user saw: the section ("news"), a coin ("BTC") or a topic ("regulation", "etf").
Every arm keeps a Beta(alpha, beta) belief about "how likely is this user to like
items with this feature":

    👍  -> alpha += 1        👎  -> beta += 1        (changing or removing a vote undoes it)

Ranking uses Thompson Sampling: draw one sample from each arm's Beta, score an item by the
mean of its arms' samples, sort. Arms with little data have wide Betas, so they sometimes
sample high and get shown (natural exploration); on top of that, with probability EPSILON an
item gets a purely random score, so a user is never locked into a filter bubble.

State is one small JSON document on users.affinity_weights:
    {"version": 1, "signals": 12, "arms": {"coin:BTC": [3.0, 1.0], "topic:etf": [1.0, 2.0], ...}}
(the stored numbers are the evidence only; the Beta(1, 1) prior is added when reading).
"""

from __future__ import annotations

import random
import re
from typing import Any, Iterable

EPSILON = 0.15  # share of exploratory (random) scores
PRIOR = (1.0, 1.0)  # Beta(1, 1) = "no opinion yet"
MIN_EVIDENCE = 1.0  # an arm needs at least one vote to be reported as liked / disliked

COIN_KEYWORDS: dict[str, list[str]] = {
    "BTC": ["bitcoin", "btc"], "ETH": ["ethereum", "ether", "eth"], "SOL": ["solana", "sol"],
    "BNB": ["bnb", "binance coin"], "XRP": ["xrp", "ripple"], "ADA": ["cardano", "ada"],
    "DOGE": ["dogecoin", "doge"], "DeFi": ["defi", "decentralized finance", "dex", "uniswap", "aave", "lending"],
}
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "etf": ["etf", "etfs", "spot etf", "blackrock", "inflows", "outflows"],
    "regulation": ["sec", "regulation", "regulator", "lawsuit", "court", "bill", "congress", "mica", "ban"],
    "macro": ["fed", "rates", "inflation", "cpi", "dollar", "recession", "treasury", "macro"],
    "security": ["hack", "exploit", "stolen", "breach", "scam", "phishing"],
    "institutional": ["institutional", "institutions", "treasury company", "strategy", "microstrategy", "fund", "bank"],
    "nft": ["nft", "nfts", "collectible", "opensea"],
    "mining": ["miner", "mining", "hashrate", "halving"],
    "stablecoins": ["stablecoin", "usdc", "usdt", "tether"],
    "technology": ["upgrade", "layer-2", "layer 2", "rollup", "mainnet", "protocol", "fork"],
    "trading": ["trader", "trading", "leverage", "liquidation", "futures", "options", "volatility"],
}
# Meme tags that are topics (investor types and moods are matched elsewhere)
MEME_TAG_TOPICS = {"hodler": "long-term", "day_trader": "trading", "swing_trader": "trading",
                   "nft_collector": "nft", "general": "humor"}


def _contains(blob: str, words: Iterable[str]) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", blob) for w in words)


def detect_coins(*texts: str) -> list[str]:
    blob = " ".join(t for t in texts if t).lower()
    return [c for c, words in COIN_KEYWORDS.items() if _contains(blob, words)]


def detect_topics(*texts: str) -> list[str]:
    blob = " ".join(t for t in texts if t).lower()
    return [t for t, words in TOPIC_KEYWORDS.items() if _contains(blob, words)]


def features(section: str, item: dict[str, Any] | None) -> list[str]:
    """The arms one dashboard item touches: its section, its coins and its topics."""
    item = item or {}
    arms = [f"section:{section}"]
    text = " ".join(str(item.get(k) or "") for k in ("title", "summary", "top", "bottom", "top_text", "bottom_text"))
    coins = set(item.get("coins") or item.get("assets") or [])
    if item.get("symbol"):
        coins.add(str(item["symbol"]).upper())
    coins |= set(detect_coins(text))
    topics = set(item.get("topics") or []) | set(detect_topics(text))
    for tag in item.get("tags") or []:
        if tag in COIN_KEYWORDS:
            coins.add(tag)
        elif tag in MEME_TAG_TOPICS:
            topics.add(MEME_TAG_TOPICS[tag])
    arms += [f"coin:{c}" for c in sorted(coins) if c in COIN_KEYWORDS]
    arms += [f"topic:{t}" for t in sorted(topics)]
    return arms


def empty_state() -> dict[str, Any]:
    return {"version": 1, "signals": 0, "arms": {}}


def _state(state: dict[str, Any] | None) -> dict[str, Any]:
    if not state or state.get("version") != 1:
        return empty_state()
    return {"version": 1, "signals": int(state.get("signals", 0)),
            "arms": {k: [float(v[0]), float(v[1])] for k, v in (state.get("arms") or {}).items()}}


def update(state: dict[str, Any] | None, arms: list[str], vote: int, *, undo: bool = False) -> dict[str, Any]:
    """One online update. vote is +1 or -1. undo=True takes a previous update back
    (the user changed or removed their vote), so the state always equals the current votes."""
    s = _state(state)
    if vote not in (1, -1):
        return s
    step = -1.0 if undo else 1.0
    for arm in arms:
        a, b = s["arms"].get(arm, [0.0, 0.0])
        if vote == 1:
            a = max(0.0, a + step)
        else:
            b = max(0.0, b + step)
        if a or b:
            s["arms"][arm] = [a, b]
        else:
            s["arms"].pop(arm, None)
    s["signals"] = max(0, s["signals"] + (-1 if undo else 1))
    return s


def rebuild(votes: Iterable[tuple[str, dict[str, Any], int]]) -> dict[str, Any]:
    """Recompute the state from stored votes (section, item snapshot, vote): used for users who
    voted before this engine existed, and a handy consistency check."""
    s = empty_state()
    for section, item, vote in votes:
        s = update(s, features(section, item), vote)
    return s


def posterior_mean(state: dict[str, Any] | None, arm: str) -> float:
    a, b = _state(state)["arms"].get(arm, [0.0, 0.0])
    return (a + PRIOR[0]) / (a + b + PRIOR[0] + PRIOR[1])


def score(state: dict[str, Any] | None, arms: list[str], rng: random.Random | None = None,
          epsilon: float = EPSILON) -> tuple[float, bool]:
    """Thompson-sampled score in [0, 1] for an item with these arms. Returns (score, explored)."""
    rng = rng or random.Random()
    if rng.random() < epsilon:
        return rng.random(), True
    s = _state(state)
    samples = []
    for arm in arms:
        a, b = s["arms"].get(arm, [0.0, 0.0])
        samples.append(rng.betavariate(a + PRIOR[0], b + PRIOR[1]))
    return (sum(samples) / len(samples) if samples else 0.5), False


def rank(items: list[dict[str, Any]], section: str, state: dict[str, Any] | None,
         rng: random.Random | None = None, prior_boost=None) -> list[dict[str, Any]]:
    """Sort items by Thompson score (+ an optional deterministic boost, e.g. "about my assets")."""
    rng = rng or random.Random()
    scored = []
    for i, item in enumerate(items):
        value, _ = score(state, features(section, item), rng)
        boost = prior_boost(item) if prior_boost else 0.0
        scored.append((value + boost, -i, item))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [item for *_, item in scored]


def summary(state: dict[str, Any] | None, top: int = 4) -> dict[str, Any]:
    """What GET /api/dashboard/affinity shows: learned likes and dislikes, by posterior mean."""
    s = _state(state)
    out: dict[str, Any] = {"signals_processed": s["signals"], "exploration_rate": EPSILON,
                           "algorithm": "Thompson Sampling over Beta-Bernoulli arms + 15% epsilon exploration"}
    for kind in ("section", "coin", "topic"):
        rows = []
        for arm, (a, b) in s["arms"].items():
            if not arm.startswith(f"{kind}:") or a + b < MIN_EVIDENCE:
                continue
            rows.append({"name": arm.split(":", 1)[1], "score": round(posterior_mean(s, arm), 3),
                         "up": int(a), "down": int(b)})
        rows.sort(key=lambda r: r["score"], reverse=True)
        out[f"liked_{kind}s"] = [r for r in rows if r["score"] > 0.5][:top]
        out[f"disliked_{kind}s"] = sorted([r for r in rows if r["score"] < 0.5], key=lambda r: r["score"])[:top]
        out[f"{kind}_scores"] = rows
    return out
