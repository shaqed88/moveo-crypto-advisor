"""Multi-source crypto news: 5 free sources fetched in parallel, normalized, deduplicated, tagged.

Sources (all free): CryptoCompare News API (only when CRYPTOCOMPARE_API_KEY is set) and the
public RSS feeds of Cointelegraph, CoinDesk, Decrypt and Bitcoin Magazine.

- Every source has its own timeout; a source that fails or is slow is skipped, the rest answer.
- Every article is normalized to {id, title, source, published_at, summary, url, coins, sentiment}.
- The same story from two outlets is kept once (same URL, or titles that are nearly identical).
- Sentiment is a transparent keyword score (bullish words minus bearish words), not an LLM call:
  free, instant and explainable. It is a hint for filtering, shown as such in the UI.
- The merged list is cached for NEWS_TTL seconds, so 100 page views cost 5 feed requests.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import feedparser

import recommender
import tools

logger = logging.getLogger("advisor.news")

RSS_SOURCES: dict[str, str] = {
    "Cointelegraph": "https://cointelegraph.com/rss",
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Decrypt": "https://decrypt.co/feed",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/.rss/full/",
}
SOURCE_TIMEOUT_S = 6.0
NEWS_TTL = 120
TITLE_SIMILARITY = 0.85  # SequenceMatcher ratio above which two titles are the same story

BULLISH = ["surge", "surges", "soar", "soars", "rally", "rallies", "jump", "jumps", "gain", "gains", "record high",
           "all-time high", "ath", "breakout", "bullish", "inflows", "approval", "approved", "adopt", "adoption",
           "upgrade", "partnership", "rebound", "rebounds", "climb", "climbs", "recover", "recovers", "boost", "launch",
           "reclaims", "rises", "rise", "higher", "bull run", "outperforms", "accumulate", "accumulation", "buys",
           "milestone", "wins", "greenlight", "expands", "growth"]
BEARISH = ["plunge", "plunges", "crash", "crashes", "drop", "drops", "fall", "falls", "slump", "slumps", "bearish",
           "outflows", "hack", "hacked", "exploit", "lawsuit", "sues", "ban", "bans", "fraud", "liquidation",
           "liquidations", "sell-off", "selloff", "decline", "declines", "tumble", "tumbles", "fear", "warning",
           "delay", "delays", "rejects", "rejected", "loss", "losses", "probe", "crackdown", "bear market",
           "sanctions", "slides", "lower", "sinks", "dumps", "collapse", "warns", "stolen", "risk", "risks",
           "lowest", "struggle", "struggles", "fine", "fined", "charged", "arrested", "outage"]
NEGATIONS = {"not", "no", "never", "without", "despite"}

_cache: dict[str, Any] = {"at": 0.0, "articles": None, "sources": {}}
_lock = asyncio.Lock()


# --- normalization ----------------------------------------------------------------
def article_id(url: str, title: str) -> str:
    return hashlib.sha1((canonical_url(url) or title).encode("utf-8")).hexdigest()[:16]


def canonical_url(url: str) -> str:
    """Same article, different tracking parameters -> same key."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), "", ""))


def _lexicon_score(text: str) -> int:
    joined = " ".join(re.findall(r"[a-z][a-z'-]*", (text or "").lower()))
    score = 0
    for lexicon, sign in ((BULLISH, 1), (BEARISH, -1)):
        for term in lexicon:
            for m in re.finditer(rf"\b{re.escape(term)}\b", joined):
                before = joined[: m.start()].split()[-2:]
                score += -sign if NEGATIONS & set(before) else sign
    return score


def sentiment(title: str, summary: str = "") -> tuple[str, int]:
    """("Bullish" | "Bearish" | "Neutral", score). The headline counts double (it is what the story is
    about); a word right after a negation ("not approved") counts the other way."""
    score = 2 * _lexicon_score(title) + _lexicon_score(summary)
    label = "Bullish" if score >= 2 else "Bearish" if score <= -2 else "Neutral"
    return label, score


def _when(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    if isinstance(value, time.struct_time):
        return datetime(*value[:6], tzinfo=timezone.utc)
    try:
        return parsedate_to_datetime(str(value)).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)


def normalize(title: str, source: str, url: str, summary: str, published: Any, extra_text: str = "") -> dict[str, Any]:
    title = tools._clean(title, 200)
    summary = tools._clean(summary)
    label, score = sentiment(title, summary)
    when = _when(published)
    return {
        "id": article_id(url, title),
        "title": title,
        "source": source,
        "published_at": when.strftime("%Y-%m-%d %H:%M UTC"),
        "summary": summary,
        "url": url or "",
        "coins": recommender.detect_coins(title, summary, extra_text),
        "topics": recommender.detect_topics(title, summary),
        "sentiment": label,
        "sentiment_score": score,
        "categories": extra_text,
        "_ts": when.timestamp(),
    }


def deduplicate(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the first (newest) copy of each story: same canonical URL or a near-identical title."""
    kept: list[dict[str, Any]] = []
    urls: set[str] = set()
    for art in sorted(articles, key=lambda a: a["_ts"], reverse=True):
        key = canonical_url(art["url"])
        if key and key in urls:
            continue
        t = art["title"].lower()
        if any(SequenceMatcher(None, t, k["title"].lower()).ratio() >= TITLE_SIMILARITY for k in kept):
            continue
        urls.add(key)
        kept.append(art)
    return kept


# --- sources ----------------------------------------------------------------------
def parse_rss(source: str, raw: str) -> list[dict[str, Any]]:
    feed = feedparser.parse(raw)
    out = []
    for e in feed.entries:
        tags = ", ".join(t.get("term", "") for t in e.get("tags", []) if t.get("term"))
        out.append(normalize(e.get("title", ""), source, e.get("link", ""),
                             e.get("summary", "") or e.get("description", ""),
                             e.get("published_parsed") or e.get("updated_parsed") or e.get("published"), tags))
    return [a for a in out if a["title"]]


# Feed-reader headers: some publishers refuse requests that ask for JSON or look like a script
RSS_HEADERS = {"accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
               "user-agent": "Mozilla/5.0 (compatible; CryptoAdvisorFeedReader/1.0; +https://moveo-crypto-advisor.pages.dev)"}


async def _rss(source: str, url: str) -> list[dict[str, Any]]:
    raw = await tools._fetch(url, {}, NEWS_TTL, as_json=False, headers=RSS_HEADERS)
    return await asyncio.to_thread(parse_rss, source, raw)


async def _cryptocompare() -> list[dict[str, Any]]:
    import os

    key = os.getenv("CRYPTOCOMPARE_API_KEY")
    if not key:
        return []
    articles = await tools._news_cryptocompare("ALL", key)
    return [normalize(a.title, a.source, a.url, a.summary,
                      datetime.strptime(a.published_at, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc),
                      a.categories) for a in articles]


async def _guarded(name: str, coro) -> tuple[str, list[dict[str, Any]] | None, str | None]:
    started = time.monotonic()
    try:
        items = await asyncio.wait_for(coro, SOURCE_TIMEOUT_S)
        return name, items, None
    except Exception as exc:  # noqa: BLE001 - one broken feed must not break the others
        detail = f"{type(exc).__name__}: {exc}"[:160] or type(exc).__name__
        logger.warning("news source %s failed after %.1fs: %s", name, time.monotonic() - started, detail)
        return name, None, detail


async def fetch_all(force: bool = False) -> dict[str, Any]:
    """All sources in parallel -> merged, deduplicated, newest first. Cached for NEWS_TTL."""
    async with _lock:
        if not force and _cache["articles"] is not None and time.monotonic() - _cache["at"] < NEWS_TTL:
            return {"articles": _cache["articles"], "sources": _cache["sources"], "cached": True}
        jobs = [_guarded("CryptoCompare", _cryptocompare())]
        jobs += [_guarded(name, _rss(name, url)) for name, url in RSS_SOURCES.items()]
        results = await asyncio.gather(*jobs)
        merged, status = [], {}
        for name, items, error in results:
            if name == "CryptoCompare" and items == [] and error is None:
                status[name] = {"ok": False, "count": 0, "error": "no CRYPTOCOMPARE_API_KEY (optional)"}
                continue
            status[name] = {"ok": error is None, "count": len(items or []), "error": error}
            merged += items or []
        articles = deduplicate(merged)
        if not articles:
            raise tools.MarketDataError("no news source reachable")
        _cache.update(at=time.monotonic(), articles=articles, sources=status)
        return {"articles": articles, "sources": status, "cached": False}


def source_family(source: str) -> str:
    """CryptoCompare articles carry the original outlet's name ("CoinDesk"); filters use the family."""
    s = source.lower()
    for name in RSS_SOURCES:
        if name.lower() in s:
            return name
    return source


def filter_articles(articles: list[dict[str, Any]], *, source: str | None = None, coin: str | None = None,
                    sentiment_label: str | None = None, category: str | None = None) -> list[dict[str, Any]]:
    out = articles
    if source and source.upper() != "ALL":
        out = [a for a in out if source.lower() in (a["source"].lower(), source_family(a["source"]).lower())]
    if coin and coin.upper() != "ALL":
        wanted = coin.upper() if coin.upper() != "DEFI" else "DeFi"
        out = [a for a in out if wanted in a["coins"]]
    if sentiment_label and sentiment_label.upper() != "ALL":
        out = [a for a in out if a["sentiment"].lower() == sentiment_label.lower()]
    if category and category.upper() != "ALL":
        cat = category.upper()
        coin_of = {"BTC": "BTC", "ETH": "ETH", "SOL": "SOL", "DEFI": "DeFi", "XRP": "XRP", "BNB": "BNB", "ADA": "ADA"}
        if cat in coin_of:
            out = [a for a in out if coin_of[cat] in a["coins"]]
        else:
            out = [a for a in out if tools._matches(cat, a["title"], a["summary"], a["categories"])]
    return out


def public(article: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in article.items() if not k.startswith("_")}


async def get_news(*, source: str | None = None, coin: str | None = None, sentiment_label: str | None = None,
                   category: str | None = None, limit: int = 9) -> dict[str, Any]:
    data = await fetch_all()
    arts = filter_articles(data["articles"], source=source, coin=coin, sentiment_label=sentiment_label,
                           category=category)
    return {"articles": [public(a) for a in arts[:limit]], "total": len(arts), "sources": data["sources"],
            "fetched_at": tools._now_iso()}
