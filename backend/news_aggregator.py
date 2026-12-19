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
import math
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
    "CryptoPotato": "https://cryptopotato.com/feed/",
    "The Defiant": "https://thedefiant.io/api/feed",
}
MAX_PER_SOURCE = 40  # some feeds carry 100 items; the newest are enough and keep dedup fast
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


def deduplicate(articles: list[dict[str, Any]], *, keep_order: bool = False) -> list[dict[str, Any]]:
    """Keep the first (newest) copy of each story: same canonical URL or a near-identical title.
    When another outlet ran the same headline, the kept copy remembers it in _also_reported_by,
    so the fact-checker still counts it as an independent source."""
    kept: list[dict[str, Any]] = []
    urls: set[str] = set()
    ordered = articles if keep_order else sorted(articles, key=lambda a: a.get("_ts", 0), reverse=True)
    for art in ordered:
        key = canonical_url(art["url"])
        if key and key in urls:
            continue
        t = art["title"].lower()
        twin = next((k for k in kept if SequenceMatcher(None, t, k["title"].lower()).ratio() >= TITLE_SIMILARITY), None)
        if twin is not None:
            others = twin.setdefault("_also_reported_by", [])
            for src in [art["source"], *art.get("_also_reported_by", [])]:
                if src != twin["source"] and src not in others:
                    others.append(src)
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
    out.sort(key=lambda a: a["_ts"], reverse=True)
    return [a for a in out if a["title"]][:MAX_PER_SOURCE]


# Feed-reader headers: some publishers refuse requests that ask for JSON or look like a script
RSS_HEADERS = {"accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
               "user-agent": "CryptoAdvisorFeedReader/1.0 (+https://moveo-crypto-advisor.pages.dev)"}


async def _rss(source: str, url: str) -> list[dict[str, Any]]:
    raw = await tools._fetch(url, {}, NEWS_TTL, as_json=False, headers=RSS_HEADERS)
    return await asyncio.to_thread(parse_rss, source, raw)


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
        jobs = [_guarded(name, _rss(name, url)) for name, url in RSS_SOURCES.items()]
        results = await asyncio.gather(*jobs)
        merged, status = [], {}
        for name, items, error in results:
            status[name] = {"ok": error is None, "count": len(items or []), "error": error}
            merged += items or []
        articles = deduplicate(merged)
        if not articles:
            raise tools.MarketDataError("no news source reachable")
        _cache.update(at=time.monotonic(), articles=articles, sources=status)
        return {"articles": articles, "sources": status, "cached": False}


def source_family(source: str) -> str:
    """Map a longer outlet name ("CoinDesk Markets") to its feed, so filters match both."""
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


# ---------------------------------------------------------------------------
# Search + fact-checking across the merged feeds (used by the anomaly explainer and verify_news_claim)
# ---------------------------------------------------------------------------
STOPWORDS = {"the", "a", "an", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for", "and", "or", "that",
             "this", "it", "its", "with", "by", "at", "from", "as", "has", "have", "had", "will", "would", "did", "do",
             "does", "true", "really", "heard", "about", "said", "says", "news", "rumor", "rumour", "claim", "claims",
             "report", "reports", "reported", "just", "today", "crypto", "i", "you", "they", "there", "what", "whether",
             "if", "any", "so", "than", "then", "been", "being", "can", "could", "into", "over", "after", "before"}
DENIAL_WORDS = re.compile(r"\b(den(y|ies|ied)|false|fake|hoax|debunk\w*|not true|misleading|refute\w*|scam alert)\b", re.I)


# A headline with the opposite verb contradicts the claim, even when the other words match
AFFIRM_WORDS = re.compile(r"\b(approv\w*|accept\w*|adopt\w*|launch\w*|legali[sz]\w*|buy(s|ing)?|bought|ris(e|es|ing)|rose|"
                          r"surg\w*|jump\w*|rall(y|ies|ied)|gain(s|ed)?)\b", re.I)
NEGATE_WORDS = re.compile(r"\b(reject\w*|den(y|ies|ied)|delay\w*|postpon\w*|block(s|ed|ing)?|ban(s|ned)?|sell(s|ing)?|sold|"
                          r"fall(s|ing)?|fell|drop\w*|plung\w*|crash\w*|not|never)\b", re.I)


def _direction(text: str) -> int:
    """+1 affirming, -1 negating, 0 unclear (neither, or both)."""
    return bool(AFFIRM_WORDS.search(text)) - bool(NEGATE_WORDS.search(text))


def contradicts(claim: str, title: str) -> bool:
    return _direction(claim) * _direction(title) == -1


def key_terms(query: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9$][A-Za-z0-9.$-]*", query)
    out: list[str] = []
    for w in words:
        lw = w.lower().strip(".-")
        if len(lw) >= 2 and lw not in STOPWORDS and lw not in out:
            out.append(lw)
    return out[:12]


def _term_hits(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def search(articles: list[dict[str, Any]], terms: list[str], *, min_hits: int | None = None) -> list[dict[str, Any]]:
    """Articles mentioning enough of the terms (title hits count double), best first, near-duplicates removed."""
    if not terms:
        return []
    need = min_hits if min_hits is not None else (1 if len(terms) <= 2 else max(2, math.ceil(len(terms) * 0.5)))
    scored = []
    for a in articles:
        title, body = a["title"].lower(), (a.get("summary") or "").lower()
        hits = sum(1 for t in terms if _term_hits(t, title) or _term_hits(t, body))
        if hits >= need:
            score = hits + sum(1 for t in terms if _term_hits(t, title))
            scored.append((score, a))
    scored.sort(key=lambda x: (x[0], x[1].get("_ts", 0)), reverse=True)
    return deduplicate([a for _, a in scored], keep_order=True)


def verify(articles: list[dict[str, Any]], query: str) -> dict[str, Any]:
    """confirmed: 2+ independent outlets report it. mixed: one outlet only, or a matching headline
    denies / debunks it. unverified_rumor: nothing in the feeds."""
    terms = key_terms(query)
    matches = search(articles, terms)
    outlets = sorted({source_family(src) for a in matches for src in [a["source"], *a.get("_also_reported_by", [])]})
    denied = any(DENIAL_WORDS.search(f"{a['title']} {a.get('summary') or ''}") or contradicts(query, a["title"])
                 for a in matches)
    if not matches:
        status = "unverified_rumor"
    elif len(outlets) >= 2 and not denied:
        status = "confirmed"
    else:
        status = "mixed"
    return {
        "status": status,
        "independent_sources_count": len(outlets),
        "sources": outlets,
        "matching_headlines": [{"title": a["title"], "source": a["source"], "url": a["url"], "sentiment": a["sentiment"]}
                               for a in matches[:6]],
        "search_terms": terms,
        "denial_found": denied,
    }


async def verify_claim(query: str) -> dict[str, Any]:
    data = await fetch_all()  # 5 sources in parallel, each with its own timeout; deduplicated; cached 2 min
    ok = [name for name, st in data["sources"].items() if st["ok"]]
    return {**verify(data["articles"], query), "feeds_checked": ok, "feeds_total": len(data["sources"])}


def coin_terms(symbol: str, name: str) -> list[str]:
    terms = [name.lower()]
    if len(symbol) >= 3 and symbol.lower() not in STOPWORDS:
        terms.append(symbol.lower())
    return terms
