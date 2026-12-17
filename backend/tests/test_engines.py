"""The upgrade's engines: feedback bandit, news aggregator, meme matching, committee, anomaly scanner.

No network and no model calls: sources and providers are replaced with fakes.
"""

import asyncio
import random
import uuid

import pytest
from fastapi.testclient import TestClient

import committee
import main
import meme_service
import news_aggregator
import recommender
import tools
import worker
from schemas import Preferences

PREFS = Preferences(interested_assets=["BTC", "SOL"], investor_type="hodler", content_types=["news", "fun"])


# =============================================================================
# recommender.py - online Beta-Bernoulli bandit
# =============================================================================
def test_features_cover_section_coins_and_topics():
    arms = recommender.features("news", {"title": "Bitcoin ETF inflows hit a record", "assets": ["BTC"]})
    assert arms[0] == "section:news" and "coin:BTC" in arms and "topic:etf" in arms


def test_online_update_and_undo_are_exact_inverses():
    arms = recommender.features("news", {"title": "Solana upgrade ships", "assets": ["SOL"]})
    s = recommender.update(None, arms, 1)
    assert s["signals"] == 1 and s["arms"]["coin:SOL"] == [1.0, 0.0]
    assert recommender.posterior_mean(s, "coin:SOL") == pytest.approx(2 / 3)  # Beta(2, 1)
    s = recommender.update(s, arms, 1, undo=True)  # the user removed the vote
    assert s == recommender.empty_state()


def test_rebuild_from_votes_equals_online_updates():
    votes = [("news", {"title": "Bitcoin ETF approval"}, 1), ("meme", {"coins": ["DOGE"]}, -1),
             ("news", {"title": "DeFi exploit drains a protocol"}, -1)]
    online = recommender.empty_state()
    for section, item, v in votes:
        online = recommender.update(online, recommender.features(section, item), v)
    assert recommender.rebuild(votes) == online


def test_ranking_learns_preferences_but_keeps_exploring():
    state = recommender.empty_state()
    for _ in range(8):
        state = recommender.update(state, ["section:news", "coin:BTC"], 1)
        state = recommender.update(state, ["section:news", "coin:DOGE"], -1)
    items = [{"id": "doge", "title": "Dogecoin news", "coins": ["DOGE"]},
             {"id": "btc", "title": "Bitcoin news", "coins": ["BTC"]}]
    rng = random.Random(1)
    firsts = [recommender.rank(items, "news", state, rng)[0]["id"] for _ in range(400)]
    btc_share = firsts.count("btc") / len(firsts)
    assert btc_share > 0.85  # learned: BTC first
    assert btc_share < 1.0  # but 15% exploration still shows DOGE first sometimes


def test_summary_reports_likes_dislikes_and_signal_count():
    s = recommender.update(None, ["section:meme", "coin:BTC"], 1)
    s = recommender.update(s, ["section:news", "topic:security"], -1)
    out = recommender.summary(s)
    assert out["signals_processed"] == 2
    assert [r["name"] for r in out["liked_coins"]] == ["BTC"]
    assert [r["name"] for r in out["disliked_topics"]] == ["security"]


# =============================================================================
# news_aggregator.py
# =============================================================================
def test_sentiment_keyword_scoring_with_negation():
    assert news_aggregator.sentiment("Bitcoin surges to a record high")[0] == "Bullish"
    assert news_aggregator.sentiment("Exchange hacked, $40M stolen")[0] == "Bearish"
    assert news_aggregator.sentiment("SEC publishes meeting schedule")[0] == "Neutral"
    assert news_aggregator.sentiment("ETF not approved this week")[1] < 0  # negation flips "approved"


def test_dedup_by_url_and_near_identical_title():
    a = news_aggregator.normalize("Bitcoin reclaims $45K as stocks rally", "CoinDesk",
                                  "https://www.coindesk.com/x/?utm_source=rss", "", "Wed, 16 Dec 2026 04:00:00 +0000")
    same_url = news_aggregator.normalize("Different headline", "CoinDesk", "https://coindesk.com/x",
                                         "", "Wed, 16 Dec 2026 03:00:00 +0000")
    same_story = news_aggregator.normalize("Bitcoin reclaims $45K as stocks rally!", "Decrypt", "https://decrypt.co/y",
                                           "", "Wed, 16 Dec 2026 02:00:00 +0000")
    other = news_aggregator.normalize("Solana ships an upgrade", "Decrypt", "https://decrypt.co/z", "",
                                      "Wed, 16 Dec 2026 01:00:00 +0000")
    kept = news_aggregator.deduplicate([other, same_story, same_url, a])
    assert [k["url"] for k in kept] == [a["url"], other["url"]]  # newest copy kept, order newest first


def test_normalized_shape_and_coin_tags():
    art = news_aggregator.normalize("<b>Ethereum</b> and Solana rally", "Decrypt", "https://d/1", "Big day for ETH.",
                                    "Wed, 16 Dec 2026 04:00:00 +0000")
    assert {"id", "title", "source", "published_at", "summary", "url", "coins", "sentiment"} <= set(art)
    assert art["title"] == "Ethereum and Solana rally" and art["coins"] == ["ETH", "SOL"]


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Bitcoin surges past a record high</title><link>https://ex.com/{s}/1</link>
<pubDate>Wed, 16 Dec 2026 04:00:00 +0000</pubDate><description>BTC up.</description></item>
</channel></rss>"""


def test_one_slow_or_broken_feed_does_not_break_the_others(monkeypatch):
    async def fetch(url, params, ttl, as_json=True, **kw):
        if "coindesk" in url:
            await asyncio.sleep(5)  # hangs past the timeout
        if "decrypt" in url:
            raise tools.MarketDataError("HTTP 500")
        return RSS.replace("{s}", url.split("/")[2])

    monkeypatch.setattr(tools, "_fetch", fetch)
    monkeypatch.setattr(news_aggregator, "SOURCE_TIMEOUT_S", 0.3)
    monkeypatch.delenv("CRYPTOCOMPARE_API_KEY", raising=False)
    news_aggregator._cache.update(at=0.0, articles=None, sources={})
    data = asyncio.run(news_aggregator.fetch_all(force=True))
    status = data["sources"]
    assert status["Cointelegraph"]["ok"] and status["Bitcoin Magazine"]["ok"]
    assert not status["CoinDesk"]["ok"] and "Timeout" in status["CoinDesk"]["error"]
    assert not status["Decrypt"]["ok"]
    # Same headline from two outlets, different URLs: kept once
    assert len(data["articles"]) == 1 and data["articles"][0]["sentiment"] == "Bullish"
    news_aggregator._cache.update(at=0.0, articles=None, sources={})


def test_filters_by_source_coin_and_sentiment():
    arts = [news_aggregator.normalize("Bitcoin surges to record", "CoinDesk", "https://a/1", "", "Wed, 16 Dec 2026 04:00:00 +0000"),
            news_aggregator.normalize("Solana outage hits network", "Decrypt", "https://a/2", "", "Wed, 16 Dec 2026 03:00:00 +0000")]
    f = news_aggregator.filter_articles
    assert [a["source"] for a in f(arts, source="decrypt")] == ["Decrypt"]
    assert [a["coins"] for a in f(arts, coin="BTC")] == [["BTC"]]
    assert [a["title"] for a in f(arts, sentiment_label="Bearish")] == ["Solana outage hits network"]


# =============================================================================
# meme_service.py
# =============================================================================
def test_library_is_big_and_well_tagged():
    assert len(meme_service.LIBRARY) >= 35
    for m in meme_service.LIBRARY:
        assert m["image_url"].startswith("https://i.imgflip.com/")
        assert m["investor_types"] and m["market_mood"] and m["coins"]
        assert set(m["market_mood"]) <= {"extreme_fear", "fear", "neutral", "greed", "any"}


def test_mood_mapping_from_fear_and_greed():
    assert [meme_service.market_mood(v) for v in (8, 30, 50, 70, 95)] == \
        ["extreme_fear", "fear", "neutral", "greed", "greed"]


def test_extreme_fear_prefers_fear_memes_and_explains_why():
    rng = random.Random(3)
    picks = [meme_service.pick(PREFS, fear_greed_value=8, rng=rng, epsilon=0) for _ in range(300)]
    fear_share = sum("extreme_fear" in p["market_mood"] for p in picks) / len(picks)
    base = sum("extreme_fear" in m["market_mood"] for m in meme_service.LIBRARY) / len(meme_service.LIBRARY)
    assert fear_share > base * 1.5
    assert any(p["match_reason"].startswith("Matched: Extreme Fear mood") for p in picks)
    assert all({"top", "bottom", "image", "template"} <= set(p) for p in picks)  # old card fields still there


def test_exclude_ids_never_repeat_until_exhausted_and_downvotes_never_return():
    rng = random.Random(5)
    seen, banned = [], {"hodl-success", "fry-nft"}
    for _ in range(len(meme_service.LIBRARY) - len(banned)):
        m = meme_service.pick(PREFS, exclude_ids=seen, downvoted=banned, rng=rng)
        assert m["id"] not in seen and m["id"] not in banned
        seen.append(m["id"])
    nxt = meme_service.pick(PREFS, exclude_ids=seen, downvoted=banned, rng=rng)  # all seen: starts over
    assert nxt["id"] not in banned and nxt["id"] != seen[-1]


# =============================================================================
# committee.py
# =============================================================================
FAKE_DATA = {
    "coin_id": "bitcoin", "symbol": "BTC",
    "snapshot": {"id": "bitcoin", "symbol": "btc", "name": "Bitcoin", "price_usd": 45000.0, "change_24h_pct": 3.9,
                 "market_cap_usd": 9e11, "volume_24h_usd": 3e10, "market_cap_rank": 1},
    "fear_greed": {"value": 8, "classification": "Extreme Fear", "updated_at": "now"},
    "news": [{"title": "Bitcoin ETF inflows surge", "source": "CoinDesk", "sentiment": "Bullish"},
             {"title": "Exchange hacked", "source": "Decrypt", "sentiment": "Bearish"}],
    "quant": {"window_days": 90, "period_return_pct": -40.2, "annualized_volatility_pct": 60.0, "sharpe_ratio": -1.2,
              "max_drawdown_pct": 45.0, "var_95_daily_pct": 5.1, "risk_level": "High", "points": ["vol 60%"]},
}


def test_quant_agent_is_deterministic_math():
    closes = {f"2026-{(i // 28) + 9:02d}-{(i % 28) + 1:02d}": 100 + (i % 7) - 3 + i * 0.1 for i in range(100)}
    r1 = committee.quant_report("bitcoin", "BTC", closes)
    r2 = committee.quant_report("bitcoin", "BTC", closes)
    assert r1 == r2 and r1["window_days"] == 90
    assert {"annualized_volatility_pct", "sharpe_ratio", "max_drawdown_pct", "var_95_daily_pct", "points"} <= set(r1)


def test_committee_schema_with_models_down_uses_labelled_rule_fallbacks(monkeypatch):
    async def data(coin):
        return FAKE_DATA

    async def broken(*a, **k):
        raise RuntimeError("no ANTHROPIC_API_KEY")

    monkeypatch.setattr(committee, "gather_data", data)
    monkeypatch.setattr(committee, "_llm", broken)
    committee._cache.clear()
    r = asyncio.run(committee.run("BTC", {"investor_type": "hodler", "risk_tolerance": "medium"}))
    for side in ("bull", "bear"):
        assert set(r[side]) >= {"headline", "points", "confidence", "model"}
        assert 1 <= r[side]["confidence"] <= 5 and r[side]["points"]
        assert r[side]["model"].startswith("Rule-based")
    assert r["verdict"]["stance"] in ("Lean Bullish", "Balanced", "Lean Bearish")
    assert "not financial advice" in r["verdict"]["disclaimer"].lower()
    assert r["quant"]["max_drawdown_pct"] == 45.0 and r["coin"]["symbol"] == "BTC"
    # second call within 15 minutes: served from the cache
    assert asyncio.run(committee.run("btc", {"investor_type": "hodler", "risk_tolerance": "medium"}))["cached"]


def test_committee_uses_structured_llm_output_when_available(monkeypatch):
    async def data(coin):
        return FAKE_DATA

    async def llm(system, user, schema):
        assert "<data>" in user and "Extreme Fear" in user
        if schema is committee.Case:
            return committee.Case(headline="h", points=["p1", "p2", "p3"], confidence=4)
        assert "<investor>" in user and "<bull>" in user and "<quant>" in user
        return committee.Verdict(stance="Balanced", summary="s", fit_for_you="f", watch=["w"])

    monkeypatch.setattr(committee, "gather_data", data)
    monkeypatch.setattr(committee, "_llm", llm)
    committee._cache.clear()
    r = asyncio.run(committee.run("BTC", {"investor_type": "hodler"}))
    assert r["bull"]["model"].startswith("OpenRouter") and r["verdict"]["stance"] == "Balanced"
    committee._cache.clear()


# =============================================================================
# worker.py - Z-score anomaly detection
# =============================================================================
def _coin(i, change, volume=1e8, cap=1e10, symbol=None):
    return {"id": f"c{i}", "symbol": symbol or f"C{i}", "name": f"Coin {i}", "change_24h_pct": change,
            "volume_24h_usd": volume, "market_cap_usd": cap}


def test_zscore_math():
    z = worker.zscores([1.0, 2.0, 3.0])
    assert z[1] == 0 and z[0] == pytest.approx(-z[2]) and z[2] == pytest.approx(1.2247, rel=1e-3)
    assert worker.zscores([5.0, 5.0, 5.0]) == [0.0, 0.0, 0.0]


def test_flags_a_price_outlier_and_a_volume_spike_but_not_noise():
    coins = [_coin(i, change=(i % 5) * 0.4 - 0.8) for i in range(30)]
    coins.append(_coin(98, change=24.0))  # a real outlier
    coins.append(_coin(99, change=0.5, volume=9e9))  # traded 90% of its market cap
    coins.append(_coin(97, change=-30.0, symbol="USDC"))  # a stablecoin depeg is skipped (out of scope here)
    alerts = worker.detect_anomalies(coins)
    kinds = {(a["coin_id"], a["kind"]) for a in alerts}
    assert ("c98", "price_move") in kinds and ("c99", "volume_spike") in kinds
    assert not any(a["coin_id"] == "c97" for a in alerts)
    assert all(abs(a["z_score"]) >= worker.Z_THRESHOLD for a in alerts)


def test_quiet_market_produces_no_alerts():
    coins = [_coin(i, change=(i % 7) * 0.1) for i in range(40)] + [_coin(50, change=2.5)]  # z high, move small
    assert not [a for a in worker.detect_anomalies(coins) if a["kind"] == "price_move"]


# =============================================================================
# HTTP: votes feed the engine, affinity, anomalies, memes, committee
# =============================================================================
@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def _login(client):
    email = f"e_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"name": "Eve", "email": email, "password": "Sup3rSecret!"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    client.put("/api/profile", json={"interested_assets": ["BTC"], "investor_type": "hodler",
                                     "content_types": ["news", "fun"], "risk_tolerance": "medium"}, headers=h)
    return h


def test_votes_update_the_learned_affinity(client):
    h = _login(client)
    item = {"title": "Bitcoin ETF inflows hit a record", "assets": ["BTC"]}
    assert client.post("/api/dashboard/vote", json={"section": "news", "item_id": "n1", "vote": 1, "item": item},
                       headers=h).status_code == 200
    a = client.get("/api/dashboard/affinity", headers=h).json()
    assert a["signals_processed"] == 1 and a["liked_coins"][0]["name"] == "BTC"
    # change the vote: the old one is undone, the new one learned
    client.post("/api/dashboard/vote", json={"section": "news", "item_id": "n1", "vote": -1, "item": item}, headers=h)
    a = client.get("/api/dashboard/affinity", headers=h).json()
    assert a["signals_processed"] == 1 and a["disliked_coins"][0]["name"] == "BTC"
    # remove it: back to nothing learned
    client.post("/api/dashboard/vote", json={"section": "news", "item_id": "n1", "vote": 0}, headers=h)
    assert client.get("/api/dashboard/affinity", headers=h).json()["signals_processed"] == 0


def test_next_meme_endpoint_honours_exclude_ids(client, monkeypatch):
    async def fg():
        from schemas import FearGreed
        return FearGreed(value=8, classification="Extreme Fear", updated_at="now")

    monkeypatch.setattr(tools, "get_fear_greed", fg)
    h = _login(client)
    seen = [m["id"] for m in meme_service.LIBRARY[:-1]]
    r = client.get(f"/api/dashboard/meme?exclude_ids={','.join(seen)}", headers=h).json()
    assert r["id"] == meme_service.LIBRARY[-1]["id"] and r["match_reason"]


def test_anomalies_endpoint_scans_when_stale(client, monkeypatch):
    calls = []

    async def scan():
        calls.append(1)
        worker._state.update(alerts=[{"coin_id": "x", "symbol": "X", "name": "X", "kind": "price_move", "z_score": 3.1,
                                      "value": 20.0, "message": "m", "detected_at": "now", "day": "d"}],
                             last_scan_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat())
        return worker._state["alerts"]

    monkeypatch.setattr(worker, "anomaly_scan", scan)
    monkeypatch.setitem(worker._state, "last_scan_at", None)
    out = client.get("/api/market/anomalies").json()
    assert calls and out["anomalies"][0]["symbol"] == "X" and out["threshold_z"] == worker.Z_THRESHOLD
    client.get("/api/market/anomalies")
    assert len(calls) == 1  # fresh scan: not repeated
    worker._state.update(alerts=[], last_scan_at=None)


def test_committee_endpoint_requires_login_and_validates(client, monkeypatch):
    assert client.post("/api/advisor/committee", json={"coin": "BTC"}).status_code == 401
    h = _login(client)
    assert client.post("/api/advisor/committee", json={"coin": "../etc"}, headers=h).status_code == 422

    async def run(coin, profile):
        assert profile["investor_type"] == "hodler" and profile["risk_tolerance"] == "medium"
        raise LookupError("Unknown coin 'NOPE'.")

    monkeypatch.setattr(committee, "run", run)
    assert client.post("/api/advisor/committee", json={"coin": "NOPE"}, headers=h).status_code == 404
