"""Market data layer: CoinGecko, news, Fear & Greed, portfolio math.

This module knows nothing about the LLM. It exposes plain async functions
that return validated data. agent.py wraps them as Claude tools.

Key decisions
- One shared httpx.AsyncClient (connection pooling, never blocks FastAPI's
  event loop).
- In-memory TTL cache per endpoint: prices 60 s, news 120 s, Fear & Greed
  5 min, coin search 24 h. Free API tiers allow few calls per minute.
- Graceful degradation on HTTP 429: retry once after a short wait, then
  serve the last cached value ("stale but real" beats "fresh but invented"),
  otherwise raise MarketDataError so the agent says data is unavailable.
- Portfolio math is deterministic Python, never the LLM (see
  calculate_portfolio_allocation).
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx

import quant

from schemas import AllocationLine, CoinSnapshot, DcaLine, DcaPlan, FearGreed, NewsArticle, PortfolioAllocation

COINGECKO_BASE = "https://api.coingecko.com/api/v3"
FEAR_GREED_URL = "https://api.alternative.me/fng/"
CRYPTOCOMPARE_NEWS_URL = "https://min-api.cryptocompare.com/data/v2/news/"
RSS_FEEDS = {  # keyless fallback when no CryptoCompare key is configured
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
}

PRICE_TTL = 60
NEWS_TTL = 120
FEAR_GREED_TTL = 5 * 60
SEARCH_TTL = 24 * 60 * 60  # coin IDs practically never change


class MarketDataError(Exception):
    """Live data could not be fetched (network, rate limit, bad response)."""


# ---------------------------------------------------------------------------
# Tiny TTL cache
# ---------------------------------------------------------------------------
class TTLCache:
    """key -> (stored_at, value). Expired entries are kept so they can be
    served as a *stale* fallback when an API rate-limits us."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, ttl: float) -> Any | None:
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        return None

    def get_stale(self, key: str) -> Any | None:
        hit = self._data.get(key)
        return hit[1] if hit else None

    def set(self, key: str, value: Any) -> None:
        self._data[key] = (time.monotonic(), value)

    def clear(self) -> None:
        self._data.clear()

    def age(self, key: str) -> float | None:
        """Seconds since the value was stored (None: never cached)."""
        hit = self._data.get(key)
        return time.monotonic() - hit[0] if hit else None

    def __len__(self) -> int:
        return len(self._data)


# ---------------------------------------------------------------------------
# Failure drill: POST /api/system/simulate-429 makes the CoinGecko wrapper behave, for up to 60 s,
# as if CoinGecko answered "429 Too Many Requests". In-memory only, expires by itself.
# ---------------------------------------------------------------------------
SIMULATED_429: dict[str, float] = {}  # host -> monotonic expiry
COINGECKO_HOST = "api.coingecko.com"


def simulate_429(seconds: float, host: str = COINGECKO_HOST) -> float:
    SIMULATED_429[host] = time.monotonic() + max(1.0, min(seconds, 60.0))
    return simulated_429_left(host)


def reset_simulated_429(host: str = COINGECKO_HOST) -> None:
    SIMULATED_429.pop(host, None)


def simulated_429_left(host: str = COINGECKO_HOST) -> float:
    left = SIMULATED_429.get(host, 0) - time.monotonic()
    if left <= 0:
        SIMULATED_429.pop(host, None)
        return 0.0
    return round(left, 1)


_cache = TTLCache()
_client: httpx.AsyncClient | None = None
_sleep = asyncio.sleep  # indirection so tests can skip the real 429 back-off wait


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            headers={"accept": "application/json", "user-agent": "crypto-advisor-mvp/1.0"},
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def _coingecko_headers() -> dict[str, str]:
    # Optional free "demo" key raises the rate limit; the app works without it.
    key = os.getenv("COINGECKO_DEMO_API_KEY")
    return {"x-cg-demo-api-key": key} if key else {}


# Per-provider telemetry for the "System & Guardrails" panel
TELEMETRY: dict[str, dict[str, Any]] = {}


def _stat(host: str) -> dict[str, Any]:
    return TELEMETRY.setdefault(host, {"requests": 0, "cache_hits": 0, "stale_served": 0, "errors": 0,
                                       "last_latency_ms": None, "last_ok_at": None, "last_error": None})


# Requests currently on the wire, by cache key. Identical concurrent requests
# (e.g. the risk card and the backtest both needing BTC history right after a
# restart) wait for the same HTTP call instead of each spending rate limit.
_inflight: dict[str, asyncio.Task] = {}


async def _fetch(url: str, params: dict[str, Any], ttl: float, *, headers: dict[str, str] | None = None,
                 as_json: bool = True) -> Any:
    """GET with cache -> request coalescing -> request -> one retry on 429 -> stale fallback."""
    cache_key = f"{url}?{sorted(params.items())}"
    host = httpx.URL(url).host
    stat = _stat(host)
    if simulated_429_left(host) > 0:
        # Drill: the provider "rate-limits" us. Same path as a real 429: stale cache, or an honest error.
        stat["errors"] += 1
        stat["last_error"] = "HTTP 429 (simulated drill)"
        if (stale := _cache.get_stale(cache_key)) is not None:
            stat["stale_served"] += 1
            return stale
        raise MarketDataError(f"request to {host} failed (HTTP 429, simulated drill) and nothing is cached yet")
    if (cached := _cache.get(cache_key, ttl)) is not None:
        stat["cache_hits"] += 1
        return cached
    if (pending := _inflight.get(cache_key)) is not None:
        stat["cache_hits"] += 1
        return await asyncio.shield(pending)
    task = asyncio.ensure_future(_fetch_network(url, params, cache_key, stat, headers, as_json))
    _inflight[cache_key] = task
    try:
        return await asyncio.shield(task)
    finally:
        if task.done():
            _inflight.pop(cache_key, None)
        else:
            task.add_done_callback(lambda _: _inflight.pop(cache_key, None))


# Circuit breaker: after a 429 that asks us to wait longer than a short retry,
# stop calling that host until the wait is over (every call during a ban can
# extend it). Meanwhile cached data is served, or the caller gets a clear error.
_cooldown_until: dict[str, float] = {}
SHORT_RETRY_S = 3.0
MAX_COOLDOWN_S = 120.0


def _retry_after(resp: httpx.Response, default: float) -> float:
    try:
        return float(resp.headers.get("retry-after", default))
    except ValueError:
        return default


async def _fetch_network(url: str, params: dict[str, Any], cache_key: str, stat: dict[str, Any],
                         headers: dict[str, str] | None, as_json: bool) -> Any:
    host = httpx.URL(url).host
    client = _get_client()
    last_error = "unknown error"
    wait_left = _cooldown_until.get(host, 0) - time.monotonic()
    attempts = 0 if wait_left > 0 else 2
    if wait_left > 0:
        last_error = f"rate limited, retry in {wait_left:.0f} s"
    for attempt in range(attempts):
        try:
            started = time.perf_counter()
            stat["requests"] += 1
            resp = await client.get(url, params=params, headers=headers)
            stat["last_latency_ms"] = round((time.perf_counter() - started) * 1000)
        except httpx.HTTPError as exc:
            last_error = f"network error: {exc.__class__.__name__}"
            break
        if resp.status_code == 429:
            wait = _retry_after(resp, 2.0)
            if attempt == 0 and wait <= SHORT_RETRY_S:
                await _sleep(wait)
                continue
            wait = min(max(wait, 10.0), MAX_COOLDOWN_S)
            _cooldown_until[host] = time.monotonic() + wait
            last_error = f"HTTP 429, rate limited for {wait:.0f} s"
            break
        if resp.is_success:
            data = resp.json() if as_json else resp.content
            _cache.set(cache_key, data)
            stat["last_ok_at"] = _now_iso()
            return data
        last_error = f"HTTP {resp.status_code}"
        break

    stat["errors"] += 1
    stat["last_error"] = last_error
    stale = _cache.get_stale(cache_key)
    if stale is not None:
        stat["stale_served"] += 1
        return stale
    raise MarketDataError(f"request to {httpx.URL(url).host} failed ({last_error})")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ---------------------------------------------------------------------------
# Coin name / ticker -> CoinGecko ID
# ---------------------------------------------------------------------------
# CoinGecko IDs are slugs ("bitcoin"), but users type "BTC" or "Bitcoin".
# Common tickers are mapped locally (fast, no API call, and unambiguous).
# Anything else goes through CoinGecko's /search endpoint.
COIN_ALIASES: dict[str, str] = {
    "btc": "bitcoin", "bitcoin": "bitcoin", "xbt": "bitcoin",
    "eth": "ethereum", "ethereum": "ethereum", "ether": "ethereum",
    "usdt": "tether", "tether": "tether",
    "usdc": "usd-coin", "usd coin": "usd-coin",
    "bnb": "binancecoin", "binance coin": "binancecoin",
    "sol": "solana", "solana": "solana",
    "xrp": "ripple", "ripple": "ripple",
    "ada": "cardano", "cardano": "cardano",
    "doge": "dogecoin", "dogecoin": "dogecoin",
    "trx": "tron", "tron": "tron",
    "ton": "the-open-network", "toncoin": "the-open-network",
    "avax": "avalanche-2", "avalanche": "avalanche-2",
    "dot": "polkadot", "polkadot": "polkadot",
    "link": "chainlink", "chainlink": "chainlink",
    "matic": "polygon-ecosystem-token", "pol": "polygon-ecosystem-token", "polygon": "polygon-ecosystem-token",
    "ltc": "litecoin", "litecoin": "litecoin",
    "shib": "shiba-inu", "shiba inu": "shiba-inu",
    "arb": "arbitrum", "arbitrum": "arbitrum",
    "op": "optimism", "optimism": "optimism",
    "atom": "cosmos", "cosmos": "cosmos",
    "near": "near", "uni": "uniswap", "uniswap": "uniswap",
    "aave": "aave", "sui": "sui", "apt": "aptos", "aptos": "aptos",
    "pepe": "pepe", "dai": "dai",
}


async def resolve_coin_id(query: str) -> str | None:
    q = query.strip().lower()
    if not q:
        return None
    if q in COIN_ALIASES:
        return COIN_ALIASES[q]
    try:
        data = await _fetch(f"{COINGECKO_BASE}/search", {"query": q}, SEARCH_TTL, headers=_coingecko_headers())
    except MarketDataError:
        # Search unavailable: assume the caller already passed a valid ID.
        return q.replace(" ", "-")
    coins = data.get("coins") or []
    if not coins:
        return None
    # Prefer an exact symbol/name/id match, then the best-ranked result.
    exact = [c for c in coins if q in (c.get("id", ""), c.get("symbol", "").lower(), c.get("name", "").lower())]
    pool = exact or coins
    pool.sort(key=lambda c: c.get("market_cap_rank") or 10**9)
    return pool[0]["id"]


# ---------------------------------------------------------------------------
# Prices
# ---------------------------------------------------------------------------
def _snapshot(row: dict[str, Any]) -> CoinSnapshot:
    return CoinSnapshot(
        id=row["id"],
        symbol=(row.get("symbol") or "").upper(),
        name=row.get("name") or row["id"],
        price_usd=row.get("current_price"),
        change_24h_pct=row.get("price_change_percentage_24h"),
        market_cap_usd=row.get("market_cap"),
        volume_24h_usd=row.get("total_volume"),
        market_cap_rank=row.get("market_cap_rank"),
        image=row.get("image"),
    )


async def _markets(ids: list[str]) -> list[CoinSnapshot]:
    rows = await _fetch(
        f"{COINGECKO_BASE}/coins/markets",
        {"vs_currency": "usd", "ids": ",".join(sorted(set(ids))), "price_change_percentage": "24h"},
        PRICE_TTL,
        headers=_coingecko_headers(),
    )
    return [_snapshot(r) for r in rows]


async def get_coin_price_and_metrics(coin_ids: list[str]) -> tuple[dict[str, Any], list[CoinSnapshot]]:
    """Returns (payload for the LLM, snapshots for the UI)."""
    resolved: dict[str, str] = {}
    unresolved: list[str] = []
    for raw in coin_ids:
        cid = await resolve_coin_id(raw)
        if cid:
            resolved[raw] = cid
        else:
            unresolved.append(raw)

    snapshots = await _markets(list(resolved.values())) if resolved else []
    found = {s.id for s in snapshots}
    not_found = unresolved + [raw for raw, cid in resolved.items() if cid not in found]

    payload: dict[str, Any] = {
        "source": "CoinGecko /coins/markets",
        "fetched_at": _now_iso(),
        "currency": "USD",
        "coins": [s.model_dump(exclude={"image"}) for s in snapshots],
        "not_found": not_found,
    }
    if not snapshots:
        payload["error"] = f"No matching coins found for: {', '.join(not_found)}. Ask the user to check the name or ticker."
    return payload, snapshots


async def get_top_market_coins(limit: int = 10) -> tuple[dict[str, Any], list[CoinSnapshot]]:
    rows = await _fetch(
        f"{COINGECKO_BASE}/coins/markets",
        {"vs_currency": "usd", "order": "market_cap_desc", "per_page": limit, "page": 1,
         "price_change_percentage": "24h"},
        PRICE_TTL,
        headers=_coingecko_headers(),
    )
    snapshots = [_snapshot(r) for r in rows]
    payload = {
        "source": "CoinGecko /coins/markets (ordered by market cap)",
        "fetched_at": _now_iso(),
        "currency": "USD",
        "coins": [s.model_dump(exclude={"image"}) for s in snapshots],
    }
    return payload, snapshots


async def get_trending_coins() -> tuple[dict[str, Any], list[CoinSnapshot]]:
    data = await _fetch(f"{COINGECKO_BASE}/search/trending", {}, PRICE_TTL, headers=_coingecko_headers())
    coins: list[dict[str, Any]] = []
    snapshots: list[CoinSnapshot] = []
    for entry in (data.get("coins") or [])[:10]:
        item = entry.get("item", {})
        d = item.get("data") or {}
        price = d.get("price")
        snap = CoinSnapshot(
            id=item.get("id", ""),
            symbol=(item.get("symbol") or "").upper(),
            name=item.get("name") or "",
            price_usd=float(price) if isinstance(price, (int, float)) else None,
            change_24h_pct=(d.get("price_change_percentage_24h") or {}).get("usd"),
            market_cap_rank=item.get("market_cap_rank"),
            image=item.get("small") or item.get("thumb"),
        )
        snapshots.append(snap)
        coins.append({**snap.model_dump(exclude={"image", "market_cap_usd", "volume_24h_usd"}),
                      "trending_position": item.get("score", 0) + 1})
    payload = {
        "source": "CoinGecko /search/trending (most searched coins, last 24h)",
        "fetched_at": _now_iso(),
        "note": "Trending = search popularity, a retail-attention signal. It is not a quality or safety signal.",
        "coins": coins,
    }
    return payload, snapshots


# ---------------------------------------------------------------------------
# Fear & Greed index (alternative.me, free, no key)
# ---------------------------------------------------------------------------
async def get_fear_greed() -> FearGreed:
    data = await _fetch(FEAR_GREED_URL, {"limit": 1}, FEAR_GREED_TTL)
    try:
        row = data["data"][0]
        return FearGreed(
            value=int(row["value"]),
            classification=row["value_classification"],
            updated_at=datetime.fromtimestamp(int(row["timestamp"]), timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise MarketDataError("unexpected Fear & Greed response") from exc


# ---------------------------------------------------------------------------
# News: CryptoCompare when a key is configured, free RSS feeds otherwise
# ---------------------------------------------------------------------------
# Keywords used to match an article to a category (title, summary, tags).
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "BTC": ["bitcoin", "btc"],
    "ETH": ["ethereum", "ether", "eth"],
    "SOL": ["solana", "sol"],
    "XRP": ["xrp", "ripple"],
    "DEFI": ["defi", "decentralized finance", "lending", "dex", "liquidity"],
    "REGULATION": ["regulat", "sec", "law", "bill", "compliance", "lawmaker", "court", "ban"],
}
CRYPTOCOMPARE_CATEGORY = {"DEFI": "DeFi", "REGULATION": "Regulation"}  # their spelling


def _clean(text: str | None, limit: int = 250) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _matches(category: str, *texts: str) -> bool:
    words = CATEGORY_KEYWORDS.get(category, [category.lower()])
    blob = " ".join(texts).lower()
    return any(re.search(rf"\b{re.escape(w)}", blob) for w in words)


async def _news_cryptocompare(category: str, key: str) -> list[NewsArticle]:
    params: dict[str, Any] = {"lang": "EN"}
    if category != "ALL":
        params["categories"] = CRYPTOCOMPARE_CATEGORY.get(category, category)
    data = await _fetch(CRYPTOCOMPARE_NEWS_URL, params, NEWS_TTL, headers={"authorization": f"Apikey {key}"})
    rows = data.get("Data")
    if not isinstance(rows, list):
        raise MarketDataError(f"CryptoCompare error: {data.get('Message') or 'bad response'}")
    return [
        NewsArticle(
            title=_clean(r.get("title"), 200),
            source=(r.get("source_info") or {}).get("name") or r.get("source") or "CryptoCompare",
            published_at=datetime.fromtimestamp(int(r.get("published_on", 0)), timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            summary=_clean(r.get("body")),
            url=r.get("url") or "",
            categories=r.get("categories") or "",
        )
        for r in rows
    ]


async def _news_rss(category: str) -> list[NewsArticle]:
    articles: list[tuple[datetime, NewsArticle]] = []
    for publisher, url in RSS_FEEDS.items():
        try:
            raw = await _fetch(url, {}, NEWS_TTL, as_json=False)
            root = ET.fromstring(raw)
        except (MarketDataError, ET.ParseError):
            continue  # one feed down is fine, the other still answers
        for item in root.findall("./channel/item"):
            title = _clean(item.findtext("title"), 200)
            summary = _clean(item.findtext("description"))
            tags = ", ".join(c.text or "" for c in item.findall("category"))
            if category != "ALL" and not _matches(category, title, summary, tags):
                continue
            try:
                published = parsedate_to_datetime(item.findtext("pubDate") or "")
            except (TypeError, ValueError):
                published = datetime.now(timezone.utc)
            articles.append((published, NewsArticle(
                title=title,
                source=publisher,
                published_at=published.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                summary=summary,
                url=item.findtext("link") or "",
                categories=tags,
            )))
    if not articles and category == "ALL":
        raise MarketDataError("no news feed reachable")
    articles.sort(key=lambda pair: pair[0], reverse=True)
    return [a for _, a in articles]


async def get_crypto_news(category: str = "ALL", limit: int = 5) -> tuple[dict[str, Any], list[NewsArticle]]:
    category = (category or "ALL").strip().upper()
    key = os.getenv("CRYPTOCOMPARE_API_KEY")
    if key:
        articles, source = await _news_cryptocompare(category, key), "CryptoCompare News API"
    else:
        articles, source = await _news_rss(category), "Cointelegraph + Decrypt RSS"
    articles = articles[:limit]
    payload: dict[str, Any] = {
        "source": source,
        "fetched_at": _now_iso(),
        "category": category,
        "articles": [a.model_dump(exclude={"categories"}) for a in articles],
    }
    if not articles:
        payload["note"] = f"No recent articles found for category '{category}'."
    return payload, articles


# ---------------------------------------------------------------------------
# Deterministic portfolio allocation - the LLM never does this math
# ---------------------------------------------------------------------------
# (coin_id, symbol, label, weight %, role)
RISK_TIERS: dict[str, list[tuple[str, str, str, int, str]]] = {
    "low": [
        ("bitcoin", "BTC", "Bitcoin", 50, "Core store-of-value holding"),
        ("ethereum", "ETH", "Ethereum", 25, "Core smart-contract platform"),
        ("usd-coin", "USDC", "USD Coin", 25, "Stablecoin buffer for DCA and dips"),
    ],
    "medium": [
        ("bitcoin", "BTC", "Bitcoin", 45, "Core store-of-value holding"),
        ("ethereum", "ETH", "Ethereum", 30, "Core smart-contract platform"),
        ("solana", "SOL", "Solana", 15, "Established high-throughput Layer-1"),
        ("usd-coin", "USDC", "USD Coin", 10, "Stablecoin reserve"),
    ],
    "high": [
        ("bitcoin", "BTC", "Bitcoin", 35, "Core store-of-value holding"),
        ("ethereum", "ETH", "Ethereum", 30, "Core smart-contract platform"),
        ("solana", "SOL", "Solana", 25, "Higher-beta Layer-1 exposure"),
        ("usd-coin", "USDC", "USD Coin", 10, "High-beta / DeFi bucket, held in USDC until the user picks specific assets"),
    ],
}
TIER_RATIONALE = {
    "low": "Capital preservation first: only the two largest assets plus a large stablecoin buffer, "
           "which also funds Dollar-Cost Averaging into dips.",
    "medium": "Balanced growth: a BTC/ETH core (75%) with a measured position in one established "
              "Layer-1 and a small stablecoin reserve.",
    "high": "Growth-oriented: still a BTC/ETH majority, more Layer-1 exposure, and a 10% bucket for "
            "higher-beta/DeFi ideas kept in stablecoins until chosen. Expect large drawdowns.",
}


def build_allocation(investment_amount_usd: float, risk_tolerance: str, prices: dict[str, float], *,
                     prices_source: str, fetched_at: str) -> PortfolioAllocation:
    """Pure function (no I/O): split an amount over a risk tier at the given prices."""
    tier = RISK_TIERS[risk_tolerance]
    missing = [cid for cid, *_ in tier if not prices.get(cid)]
    if missing:
        raise MarketDataError(f"missing live prices for: {', '.join(missing)}")

    total_cents = round(investment_amount_usd * 100)
    lines: list[AllocationLine] = []
    allocated_cents = 0
    for i, (cid, symbol, label, pct, role) in enumerate(tier):
        # The last line takes the rounding remainder, so the parts always sum
        # to exactly the invested amount.
        cents = total_cents - allocated_cents if i == len(tier) - 1 else round(total_cents * pct / 100)
        allocated_cents += cents
        usd = cents / 100
        price = prices[cid]
        lines.append(AllocationLine(
            coin_id=cid, symbol=symbol, name=label, percent=pct, usd=usd,
            price_usd=price, quantity=round(usd / price, 8), role=role,
        ))

    return PortfolioAllocation(
        investment_amount_usd=total_cents / 100,
        risk_tolerance=risk_tolerance,
        lines=lines,
        rationale=TIER_RATIONALE[risk_tolerance],
        prices_source=prices_source,
        fetched_at=fetched_at,
    )


def build_dca_plan(alloc: PortfolioAllocation, months: int) -> DcaPlan:
    """Spread each line over `months` equal buys. Cents are exact: every month
    buys the rounded-down amount and the final month also takes the remainder."""
    lines = []
    for line in alloc.lines:
        cents = round(line.usd * 100)
        monthly = cents // months
        lines.append(DcaLine(symbol=line.symbol, monthly_usd=monthly / 100,
                             final_month_usd=(cents - monthly * (months - 1)) / 100))
    total = round(alloc.investment_amount_usd * 100)
    monthly_total = sum(round(l.monthly_usd * 100) for l in lines)
    return DcaPlan(months=months, monthly_usd=monthly_total / 100,
                   final_month_usd=(total - monthly_total * (months - 1)) / 100, lines=lines)


async def calculate_portfolio_allocation(investment_amount_usd: float, risk_tolerance: str, *,
                                         mode: str = "lump_sum", dca_months: int | None = None) -> PortfolioAllocation:
    tier = RISK_TIERS[risk_tolerance]
    prices = {s.id: s.price_usd for s in await _markets([cid for cid, *_ in tier])}
    alloc = build_allocation(investment_amount_usd, risk_tolerance, prices,
                             prices_source="CoinGecko /coins/markets", fetched_at=_now_iso())
    if mode == "dca":
        alloc.mode = "dca"
        alloc.dca = build_dca_plan(alloc, dca_months or 12)
    return alloc


# ---------------------------------------------------------------------------
# Historical prices + the quant engine (risk, backtest, stress test)
# ---------------------------------------------------------------------------
HISTORY_TTL = 60 * 60  # daily closes only change once a day
CHART_TTL = 10 * 60
HISTORY_DAYS = 200  # a little more than the longest window (180) so it is always full
CHART_MAX_POINTS = 240  # enough for a smooth chart, small enough to send fast


# Daily closes also go to a small JSON file per coin. They change once a day,
# so a server restart should not spend the (tight) free rate limit on them again,
# and a slightly old file beats an error when CoinGecko is rate-limiting us.
HISTORY_DIR = Path(os.getenv("HISTORY_CACHE_DIR", Path(__file__).resolve().parent / ".cache" / "history"))
HISTORY_STALE_OK_S = 3 * 24 * 60 * 60


def _history_file(coin_id: str) -> Path:
    return HISTORY_DIR / f"{re.sub(r'[^a-z0-9-]', '_', coin_id.lower())}.json"


def _read_history_file(coin_id: str, max_age_s: float) -> dict[str, float] | None:
    try:
        saved = json.loads(_history_file(coin_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if time.time() - saved.get("saved_at", 0) > max_age_s:
        return None
    return saved.get("closes") or None


async def get_daily_closes(coin_id: str) -> dict[str, float]:
    """{date: close} for the last HISTORY_DAYS days: disk (< 1 h) -> API -> older disk copy."""
    if (fresh := _read_history_file(coin_id, HISTORY_TTL)) is not None:
        _stat(httpx.URL(COINGECKO_BASE).host)["cache_hits"] += 1
        return fresh
    try:
        data = await _fetch(f"{COINGECKO_BASE}/coins/{coin_id}/market_chart",
                            {"vs_currency": "usd", "days": HISTORY_DAYS, "interval": "daily"},
                            HISTORY_TTL, headers=_coingecko_headers())
    except MarketDataError:
        if (old := _read_history_file(coin_id, HISTORY_STALE_OK_S)) is not None:
            return old
        raise
    closes = quant.daily_closes(data.get("prices") or [])
    if len(closes) < 30:
        raise MarketDataError(f"not enough price history for {coin_id}")
    try:
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        _history_file(coin_id).write_text(json.dumps({"saved_at": time.time(), "closes": closes}), encoding="utf-8")
    except OSError:
        pass  # a read-only disk only costs us the restart cache
    return closes


async def _tier_history(risk_tolerance: str, window_days: int):
    """Weights, symbols and aligned price history for a risk tier's coins."""
    tier = RISK_TIERS[risk_tolerance]
    weights = {cid: pct / 100 for cid, _, _, pct, _ in tier}
    symbols = {cid: sym for cid, sym, *_ in tier}
    series = {}
    for cid in weights:  # one at a time: gentler on CoinGecko's free rate limit
        if cid not in quant.STABLECOINS:
            series[cid] = await get_daily_closes(cid)
    try:
        dates, prices = quant.align(series, window_days)
    except ValueError as exc:
        raise MarketDataError(str(exc)) from exc
    return weights, symbols, dates, prices


def _quant_meta() -> dict[str, Any]:
    return {"source": "CoinGecko /coins/{id}/market_chart (daily closes)", "fetched_at": _now_iso()}


async def analyze_portfolio_risk(investment_amount_usd: float, risk_tolerance: str,
                                 window_days: int = 180) -> dict[str, Any]:
    weights, symbols, dates, prices = await _tier_history(risk_tolerance, window_days)
    result = quant.portfolio_risk(investment_amount_usd, weights, symbols, dates, prices)
    return {"risk_tolerance": risk_tolerance, **result, **_quant_meta()}


async def backtest_dca_vs_lumpsum(investment_amount_usd: float, risk_tolerance: str,
                                  window_days: int = 180, frequency: str = "monthly") -> dict[str, Any]:
    weights, _, dates, prices = await _tier_history(risk_tolerance, window_days)
    result = quant.backtest(investment_amount_usd, weights, dates, prices, frequency)
    return {"risk_tolerance": risk_tolerance, **result, **_quant_meta()}


def simulate_market_shock(investment_amount_usd: float, risk_tolerance: str) -> dict[str, Any]:
    """No network: a shock is a percentage of today's dollar holdings."""
    tier = RISK_TIERS[risk_tolerance]
    usd = quant.split_cents(investment_amount_usd, [pct for *_, pct, _ in tier])
    lines = [{"coin_id": cid, "symbol": sym, "usd": u} for (cid, sym, *_), u in zip(tier, usd)]
    return {"risk_tolerance": risk_tolerance, **quant.stress_test(lines)}


async def get_coin_chart(coin: str, days: int) -> dict[str, Any]:
    """Price series + key stats for the interactive chart (7D/30D: hourly, 90D: daily)."""
    coin_id = await resolve_coin_id(coin)
    if not coin_id:
        raise MarketDataError(f"unknown coin '{coin}'")
    data = await _fetch(f"{COINGECKO_BASE}/coins/{coin_id}/market_chart",
                        {"vs_currency": "usd", "days": days}, CHART_TTL, headers=_coingecko_headers())
    raw = [(ms, p) for ms, p in (data.get("prices") or []) if p]
    if len(raw) < 2:
        raise MarketDataError(f"no chart data for {coin_id}")
    step = max(1, len(raw) // CHART_MAX_POINTS)
    sampled = raw[::step]
    if sampled[-1] != raw[-1]:
        sampled.append(raw[-1])  # always end on the latest price
    prices = [p for _, p in raw]
    return {
        "coin_id": coin_id,
        "days": days,
        "points": [{"t": int(ms), "price": p} for ms, p in sampled],
        "first_usd": prices[0],
        "last_usd": prices[-1],
        "change_pct": round((prices[-1] / prices[0] - 1) * 100, 2),
        "high_usd": max(prices),
        "low_usd": min(prices),
        "max_drawdown_pct": round(quant.max_drawdown(prices)[0] * 100, 2),
        "source": "CoinGecko /coins/{id}/market_chart",
        "fetched_at": _now_iso(),
    }


def cache_age(url: str, params: dict[str, Any]) -> float | None:
    return _cache.age(f"{url}?{sorted(params.items())}")
