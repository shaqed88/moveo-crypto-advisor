"""The upgrade's engines: feedback bandit, news aggregator, meme matching, committee, anomaly scanner.

No network and no model calls: sources and providers are replaced with fakes.
"""

import asyncio
import json
import time

import httpx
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


# =============================================================================
# quant.what_if + POST /api/quant/stress-test
# =============================================================================
import quant  # noqa: E402


def test_what_if_math_is_exact_per_asset_class():
    lines = [{"coin_id": "binancecoin", "symbol": "BNB", "usd": 1000.0},
             {"coin_id": "bitcoin", "symbol": "BTC", "usd": 1000.0},
             {"coin_id": "tether", "symbol": "USDT", "usd": 500.0}]
    r = quant.what_if("exchange_collapse", lines)
    assert (r["before_usd"], r["after_usd"], r["delta_usd"], r["delta_pct"]) == (2500.0, 1580.0, -920.0, -36.8)
    assert r["worst_hit"] == {"symbol": "BNB", "shock_pct": -70, "delta_usd": -700.0}
    assert r["est_max_drawdown_pct"] == pytest.approx(36.8 * 1.3)
    assert [l["after_usd"] for l in r["lines"]] == [300.0, 780.0, 500.0]  # stablecoin holds $1


def test_what_if_cents_and_classes():
    assert quant.asset_class("dogecoin") == "meme" and quant.asset_class("solana") == "alt"
    assert quant.asset_class("usd-coin") == "stable" and quant.asset_class("ethereum") == "eth"
    r = quant.what_if("altcoin_winter", [{"coin_id": "solana", "symbol": "SOL", "usd": 33.33}])
    assert r["delta_usd"] == -20.0 and r["after_usd"] == 13.33  # 33.33 * -60% = -19.998 -> -20.00 cents-exact
    assert quant.what_if("btc_drop_30", [])["delta_pct"] == 0.0
    with pytest.raises(KeyError):
        quant.what_if("moon", [])


def test_stress_test_endpoint_demo_then_saved(client):
    auth_headers = _login(client)
    r = client.post("/api/quant/stress-test", json={"scenario_id": "btc_drop_30"}, headers=auth_headers)
    assert r.status_code == 200 and r.json()["portfolio_source"].startswith("Demo")
    assert r.json()["before_usd"] == 10000.0 and r.json()["delta_usd"] == -3165.0  # 4500*.3+3000*.38+1500*.45
    alloc = {"investment_amount_usd": 2000, "risk_tolerance": "high", "rationale": "r", "prices_source": "t",
             "fetched_at": "now", "lines": [
                 {"coin_id": "dogecoin", "symbol": "DOGE", "name": "Dogecoin", "percent": 50, "usd": 1000,
                  "price_usd": 0.1, "quantity": 10000, "role": "meme"},
                 {"coin_id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "percent": 50, "usd": 1000,
                  "price_usd": 50000, "quantity": 0.02, "role": "core"}]}
    assert client.post("/api/portfolios", json={"name": "Mine", "allocation": alloc}, headers=auth_headers).status_code == 201
    r = client.post("/api/quant/stress-test", json={"scenario_id": "btc_drop_30"}, headers=auth_headers).json()
    assert r["portfolio_source"] == 'Your saved portfolio "Mine"' and r["delta_usd"] == -850.0
    assert r["worst_hit"]["symbol"] == "DOGE" and "not financial advice" in r["disclaimer"]


def test_stress_test_rejects_bad_input(client):
    auth_headers = _login(client)
    assert client.post("/api/quant/stress-test", json={"scenario_id": "moon"}, headers=auth_headers).status_code == 422
    assert client.post("/api/quant/stress-test", json={"scenario_id": "btc_drop_30", "x": 1},
                       headers=auth_headers).status_code == 422
    assert client.post("/api/quant/stress-test", json={"scenario_id": "btc_drop_30"}).status_code == 401


# =============================================================================
# agent_trace + persistence ("How I got this")
# =============================================================================
import agent_trace  # noqa: E402


def test_trace_tags_and_cost():
    assert agent_trace.model_tag("OpenRouter · z-ai/glm-5.3:free (free)") == "openrouter:free"
    assert agent_trace.model_tag("Claude · claude-haiku-5-5") == "claude-haiku"
    assert agent_trace.model_tag(None) == "rule-fallback"
    t = agent_trace.build(model_label="Claude · claude-haiku-5-5", total_latency_ms=10,
                          input_tokens=1_000_000, output_tokens=200_000)
    assert t["estimated_cost_usd"] == pytest.approx(0.20)  # 0.10 + 0.2 * 0.50
    assert agent_trace.build(model_label="OpenRouter · x:free", total_latency_ms=1)["estimated_cost_usd"] == 0.0
    assert agent_trace.build(model_label="Claude · h", total_latency_ms=1, cache_hit=True,
                             input_tokens=10**6)["estimated_cost_usd"] == 0.0


def test_insight_trace_is_stored_then_served_as_cache_hit(client, monkeypatch):
    h = _login(client)

    async def gen(prefs, prices, news, fg):
        return "A data-backed insight " * 5, "OpenRouter · z-ai/glm-5.3:free (free)"
    monkeypatch.setattr(main.dashboard, "generate_insight", gen)
    monkeypatch.setattr(main, "INSIGHT_WAIT_S", 60)  # a slow test machine must not fall back to the instant preview
    first = client.get("/api/dashboard/insight", headers=h).json()
    tr = first["trace"]
    assert tr["model_used"] == "openrouter:free" and tr["estimated_cost_usd"] == 0.0
    assert {s["name"] for s in tr["tools_called"]} >= {"get_prices", "get_news", "get_fear_greed", "write_insight"}
    again = client.get("/api/dashboard/insight", headers=h).json()
    assert again["cached"] is True and again["trace"]["cache_hit"] is True


def test_chat_trace_persists_with_the_message(client, monkeypatch):
    h = _login(client)

    async def fake_turn(session, text, mode):
        yield {"type": "text", "text": "Hi."}
        yield {"type": "trace", "trace": agent_trace.build(model_label="OpenRouter · m:free", total_latency_ms=42,
                                                          tools_called=[{"name": "get_fear_greed", "latency_ms": 7,
                                                                         "status": "ok", "summary": "50"}])}
        yield {"type": "done"}
    monkeypatch.setattr(main.agent, "run_turn", fake_turn)
    body = client.post("/api/chat", json={"message": "hello"}, headers=h).text
    sid = json.loads(body.split("data: ", 2)[1].strip())["session"]["id"]
    msgs = client.get(f"/api/sessions/{sid}/messages", headers=h).json()
    assert msgs[1]["trace"]["total_latency_ms"] == 42 and msgs[1]["trace"]["tools_called"][0]["name"] == "get_fear_greed"
    assert msgs[0]["trace"] is None  # the user's own message has none


# =============================================================================
# verify_news_claim (fact-checker) + anomaly explainer
# =============================================================================
def _art(title, source, url, summary=""):
    return news_aggregator.normalize(title, source, url, summary, None)


def test_verify_counts_independent_outlets_through_dedup():
    arts = news_aggregator.deduplicate([
        _art("SEC approves spot Solana ETF", "Cointelegraph", "https://ct.com/a"),
        _art("SEC approves spot Solana ETF", "Decrypt", "https://decrypt.co/b"),           # same headline, 2nd outlet
        _art("SEC approves spot Solana ETF", "Decrypt", "https://decrypt.co/b?utm=x"),     # same URL: not a new source
        _art("Bitcoin miners sell coins", "CoinDesk", "https://cd.com/c"),
    ])
    assert len(arts) == 2  # the reader sees the story once
    r = news_aggregator.verify(arts, "Is it true the SEC approved a Solana ETF?")
    assert r["status"] == "confirmed" and r["independent_sources_count"] == 2
    assert r["sources"] == ["Cointelegraph", "Decrypt"] and len(r["matching_headlines"]) == 1


def test_verify_mixed_and_rumor():
    one = [_art("Exchange X halts withdrawals", "CoinDesk", "https://cd.com/1")]
    assert news_aggregator.verify(one, "Exchange X halts withdrawals")["status"] == "mixed"  # single outlet
    denied = [_art("Exchange X halts withdrawals", "CoinDesk", "https://cd.com/1"),
              _art("Exchange X denies it halts withdrawals", "Decrypt", "https://d.co/2")]
    r = news_aggregator.verify(denied, "Exchange X halts withdrawals")
    assert r["status"] == "mixed" and r["denial_found"] and r["independent_sources_count"] == 2
    r = news_aggregator.verify(one, "Elon Musk buys a Dogecoin island")
    assert r == {**r, "status": "unverified_rumor", "independent_sources_count": 0, "matching_headlines": []}


def test_verify_news_claim_tool_runs_in_the_agent(monkeypatch):
    import agent

    async def fake_fetch(force=False):
        return {"articles": [_art("SEC approves spot Solana ETF", "Cointelegraph", "https://ct.com/a")],
                "sources": {"Cointelegraph": {"ok": True}, "CoinDesk": {"ok": False}}}
    monkeypatch.setattr(news_aggregator, "fetch_all", fake_fetch)
    out = asyncio.run(agent._run_tool(agent.Session(id="t"), "verify_news_claim", {"query": "SEC Solana ETF"}))
    data = json.loads(out.result_for_llm)
    assert not out.is_error and data["status"] == "mixed" and data["feeds_checked"] == ["Cointelegraph"]
    assert out.summary.startswith("Mixed evidence: 1 independent source")
    bad = asyncio.run(agent._run_tool(agent.Session(id="t"), "verify_news_claim", {"query": "x", "extra": 1}))
    assert bad.is_error


ALERT = {"coin_id": "ethena", "symbol": "ENA", "name": "Ethena", "kind": "price_move", "z_score": 3.0, "value": 13.9,
         "message": "Ethena jumped +13.9% in 24h."}


def test_explainer_skips_llm_without_news_and_uses_it_with_news(monkeypatch):
    calls = []

    async def fake_llm(a, related):
        calls.append(related)
        return "Ethena rose after a listing headline (Decrypt). It is a plausible catalyst.", "OpenRouter · m:free (free)"
    monkeypatch.setattr(worker, "_llm_explanation", fake_llm)
    none = asyncio.run(worker.explain(dict(ALERT), [_art("Bitcoin miners sell", "CoinDesk", "https://c/1")], use_llm=True))
    assert "No clear news catalyst found in the 5 feeds" in none["explanation"] and calls == []
    news = [_art("Ethena lists on a major exchange", "Decrypt", "https://d/1")]
    out = asyncio.run(worker.explain(dict(ALERT), news, use_llm=True))
    assert out["explanation_model"].startswith("OpenRouter") and out["related_news"][0]["source"] == "Decrypt"
    rules = asyncio.run(worker.explain(dict(ALERT), news, use_llm=False))  # daily budget spent -> rules
    assert rules["explanation_model"].startswith("Rule-based") and "possible link, not a proven cause" in rules["explanation"]


def test_scan_writes_db_and_calls_llm_only_for_new_anomalies(monkeypatch):
    import uuid as _uuid
    from types import SimpleNamespace as NS

    coin_id = f"coin-{_uuid.uuid4().hex[:6]}"
    coins = [NS(model_dump=lambda c=c: c) for c in
             [_coin(i, 0.5 * (i % 3)) for i in range(30)] +
             [{**_coin(99, 25.0), "id": coin_id, "symbol": "ZZZ", "name": "Zed"}]]

    async def market(n):
        return None, coins
    async def fetch(force=False):
        return {"articles": [_art("Zed token soars on upgrade", "Decrypt", "https://d/z")], "sources": {}}
    llm_calls, stores = [], []

    async def fake_llm(a, related):
        llm_calls.append(a["symbol"])
        return "Zed rose on an upgrade headline (Decrypt). Possibly related.", "OpenRouter · m:free (free)"
    real_store = worker._store
    monkeypatch.setattr(worker.tools, "get_top_market_coins", market)
    monkeypatch.setattr(news_aggregator, "fetch_all", fetch)
    monkeypatch.setattr(worker, "_llm_explanation", fake_llm)
    monkeypatch.setattr(worker, "_store", lambda alerts, day: (stores.append(len(alerts)), real_store(alerts, day)))
    worker._state["stored"].clear()
    worker._state["explain_budget"] = ["", 0]

    first = asyncio.run(worker.anomaly_scan())
    zed = next(a for a in first if a["coin_id"] == coin_id)
    assert zed["explanation"].startswith("Zed rose") and llm_calls == ["ZZZ"] and stores == [1]
    asyncio.run(worker.anomaly_scan())  # same anomaly again: no DB write, no LLM call
    assert llm_calls == ["ZZZ"] and stores == [1]
    worker._state["stored"].clear()     # a restart forgets memory: the DB check still prevents re-explaining
    asyncio.run(worker.anomaly_scan())
    assert llm_calls == ["ZZZ"] and stores == [1]
    stored = [a for a in worker.recent_alerts(limit=50) if a["coin_id"] == coin_id][0]
    assert stored["explanation"].startswith("Zed rose")


# =============================================================================
# meme_ai: AI meme of the day (catalog, moods, structured output, fallback, cache, votes)
# =============================================================================
import meme_ai  # noqa: E402
from schemas import FearGreed, Preferences  # noqa: E402

PREFS = Preferences(interested_assets=["BTC", "SOL"], investor_type="day_trader", content_types=["fun"])
PRICES = {"coins": [{"symbol": "BTC", "change_24h_pct": -1.0}, {"symbol": "SOL", "change_24h_pct": -7.4}]}
NEWS = {"articles": [{"title": "Solana network halts for 2 hours", "source": "Decrypt"}]}
FG = FearGreed(value=18, classification="Extreme Fear", updated_at="now")


def test_template_catalog_is_well_formed():
    assert len(meme_ai.TEMPLATES) >= 24 and set(meme_ai.MOODS) == {"crash", "fomo", "crab_sideways", "ath", "neutral", "degen"}
    labels = set(meme_service.INVESTOR_LABEL.values())
    for t in meme_ai.TEMPLATES:
        assert t["image_url"].startswith("https://i.imgflip.com/") and set(t["moods"]) <= set(meme_ai.MOODS)
        assert set(t["investor_types"]) <= labels and t["fallback_top"] and t["fallback_bottom"]
    assert all(set(m["moods"]) <= set(meme_ai.MOODS) for m in meme_service.LIBRARY)
    assert len(meme_ai.TEMPLATES) >= 40 and len(meme_service.LIBRARY) >= 70
    assert len({t["id"] for t in meme_ai.TEMPLATES}) == len(meme_ai.TEMPLATES)
    assert len({m["id"] for m in meme_service.LIBRARY}) == len(meme_service.LIBRARY)
    for m in meme_service.LIBRARY:
        assert m["image_url"].startswith("https://") and (m["top_text"] or m["bottom_text"])
        assert set(m["investor_types"]) <= labels and set(m["market_mood"]) <= {"any", "fear", "extreme_fear", "neutral", "greed"}


def test_market_moods_and_context():
    assert meme_ai.market_moods(18, -7.4, "day_trader") == ["crash", "degen"]
    assert meme_ai.market_moods(80, 9.0) == ["ath", "fomo"]
    assert meme_ai.market_moods(50, 0.4) == ["crab_sideways"] and meme_ai.market_moods(None, None) == ["neutral"]
    ctx = meme_ai.context(PREFS, PRICES, NEWS, FG)
    assert ctx["coin"] == "SOL" and ctx["move_text"] == "-7.4%" and ctx["headline"]["source"] == "Decrypt"


def test_rule_fallback_caption_and_card_shape(monkeypatch):
    async def no_model(ctx, cands):
        raise RuntimeError("quota")
    monkeypatch.setattr(meme_ai, "_llm", no_model)

    async def no_live():
        return []
    monkeypatch.setattr(meme_ai, "live_templates", no_live)
    card = asyncio.run(meme_ai.generate(PREFS, PRICES, NEWS, FG, "2026-12-17"))
    assert card["model"] == meme_ai.RULE_LABEL and card["ai_generated"] is False
    assert {"crash", "degen"} & set(card["moods"]) and "{" not in card["top_text"] + card["bottom_text"]
    assert card["id"] == f"ai-2026-12-17-{card['template_id']}" and card["top"] == card["top_text"]  # legacy aliases
    assert card["match_reason"] == card["why_picked"]


def test_llm_meme_is_validated_against_candidates(monkeypatch):
    import agent
    from types import SimpleNamespace as NS

    replies = [meme_ai.AIMeme(template_id="not-a-template", top_text="x", bottom_text="y", why_picked="w", source_headline=""),
               None]

    class Fake:
        def __init__(self):
            self.messages = NS(parse=self.parse)

        async def parse(self, **kw):
            assert "<templates>" in kw["messages"][0]["content"] and kw["output_format"] is meme_ai.AIMeme
            out = replies.pop(0)
            return NS(parsed_output=out, stop_reason="end_turn")
    monkeypatch.setattr(agent, "_client", Fake())
    monkeypatch.delenv("CLAUDE_FALLBACK", raising=False)
    ctx = meme_ai.context(PREFS, PRICES, NEWS, FG)
    cands = meme_ai.candidates(PREFS, ctx["moods"], ctx["coin"], "2026-12-17")
    with pytest.raises(RuntimeError):  # a hallucinated template id is rejected
        asyncio.run(meme_ai._llm(ctx, cands))
    good = meme_ai.AIMeme(template_id=cands[1]["id"], top_text="SOL -7.4% today", bottom_text="Me: buying the dip",
                          why_picked="Extreme Fear and you trade daily.", source_headline=NEWS["articles"][0]["title"])
    replies[:] = [good]
    meme, model = asyncio.run(meme_ai._llm(ctx, cands))
    assert meme.template_id == cands[1]["id"] and model.startswith("Claude")  # the Fake is not the free client


def test_daily_meme_endpoint_caches_and_votes(client, monkeypatch):
    h = _login(client)
    calls = []

    async def gen(prefs, prices, news, fg, day):
        calls.append(day)
        ctx = meme_ai.context(prefs, None, None, None)
        m = meme_ai.AIMeme(template_id="this-is-fine", top_text="BTC -3% today", bottom_text="This is fine",
                           why_picked="Fear today.", source_headline="")
        return meme_ai.to_card(m, ctx, day, "OpenRouter · m:free (free)")
    monkeypatch.setattr(main.meme_ai, "generate", gen)
    first = client.get("/api/memes/daily", headers=h).json()
    assert first["cached"] is False and first["ai_generated"] and first["trace"]["model_used"] == "openrouter:free"
    again = client.post("/api/memes/daily", headers=h).json()
    assert again["cached"] is True and again["trace"]["cache_hit"] and again["id"] == first["id"] and calls == [calls[0]]
    # the AI meme uses the normal vote path (Thompson sampling + context_snapshot)
    item = {k: first[k] for k in ("top_text", "bottom_text", "coins", "investor_types", "moods", "template_id")}
    r = client.post("/api/dashboard/vote", json={"section": "meme", "item_id": first["id"], "vote": 1, "item": item},
                    headers=h)
    assert r.status_code == 200
    assert client.get("/api/dashboard/affinity", headers=h).json()["signals_processed"] == 1
    assert client.get("/api/memes/daily").status_code == 401


def test_imgflip_live_filter_keeps_only_safe_top_bottom_templates():
    raw = [
        {"id": "1", "name": "Absolute Cinema", "url": "https://i.imgflip.com/8d317n.png", "box_count": 2},
        {"id": "181913649", "name": "Drake Hotline Bling", "url": "https://i.imgflip.com/30b1gx.jpg", "box_count": 2},
        {"id": "3", "name": "George Bush 9/11", "url": "https://i.imgflip.com/3gdsh1.jpg", "box_count": 2},
        {"id": "4", "name": "Gru's Plan", "url": "https://i.imgflip.com/26jxvz.jpg", "box_count": 4},
        {"id": "5", "name": "Success Kid", "url": "https://i.imgflip.com/1bhk.jpg", "box_count": 2},  # in our catalog
        {"id": "6", "name": "Odd", "url": "http://evil.example/x.gif", "box_count": 2},
    ]
    out = meme_ai.filter_live(raw)
    assert [t["id"] for t in out] == ["imgflip-1"] and out[0]["live"] is True


def test_generate_offers_live_templates_and_survives_imgflip_down(monkeypatch):
    live = [{"id": "imgflip-1", "name": "Absolute Cinema", "image_url": "https://i.imgflip.com/8d317n.png",
             "moods": [], "investor_types": [], "coins": [], "live": True}]
    seen = []

    async def fake_live():
        meme_ai._LIVE_BY_ID.update({t["id"]: t for t in live})
        return live

    async def llm(ctx, cands):
        seen.append([c["id"] for c in cands])
        return meme_ai.AIMeme(template_id="imgflip-1", top_text="SOL -7.4% in Extreme Fear", bottom_text="Absolute cinema",
                              why_picked="Popular today.", source_headline=""), "OpenRouter · m:free (free)"
    monkeypatch.setattr(meme_ai, "live_templates", fake_live)
    monkeypatch.setattr(meme_ai, "_llm", llm)
    card = asyncio.run(meme_ai.generate(PREFS, PRICES, NEWS, FG, "2026-12-17"))
    assert "imgflip-1" in seen[0] and len(seen[0]) == 5  # 4 from our catalog + today's live pick
    assert card["image_url"].endswith("8d317n.png") and card["title"] == "Absolute Cinema"

    async def down():
        return []

    async def no_model(ctx, cands):
        raise RuntimeError("quota")
    monkeypatch.setattr(meme_ai, "live_templates", down)
    monkeypatch.setattr(meme_ai, "_llm", no_model)
    card = asyncio.run(meme_ai.generate(PREFS, PRICES, NEWS, FG, "2026-12-17"))
    assert card["template_id"] in meme_ai.BY_ID and "{" not in card["top_text"]  # catalog + fallback caption


# =============================================================================
# imgflip unreachable, meme remix, simulate-429 drill, pulse
# =============================================================================
def test_imgflip_unreachable_falls_back_to_catalog(monkeypatch):
    import httpx as _httpx

    class Boom:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *e):
            return False

        async def get(self, *a, **k):
            raise _httpx.ConnectTimeout("imgflip down")
    monkeypatch.setattr(meme_ai.httpx, "AsyncClient", Boom)
    monkeypatch.setitem(meme_ai._live, "items", [])
    monkeypatch.setitem(meme_ai._live, "at", 0.0)
    assert asyncio.run(meme_ai.live_templates()) == [] and "imgflip down" in meme_ai._live["error"]


def _ctx():
    return meme_ai.context(PREFS, PRICES, NEWS, FG)


def test_remix_tones_rule_fallback_and_daily_cap(monkeypatch):
    calls = []

    async def llm(template, tone, ctx, before):
        calls.append(tone)
        if tone == "sarcastic":
            raise RuntimeError("quota")
        return f"{tone} top", f"{tone} bottom", "OpenRouter · m:free (free)"
    monkeypatch.setattr(meme_ai, "_remix_llm", llm)
    monkeypatch.setattr(meme_ai, "REMIX_LLM_PER_DAY", 2)
    meme_ai._remix_used.clear(); meme_ai._remix_cache.clear()
    t = meme_ai.find_template("this-is-fine")
    a = asyncio.run(meme_ai.remix(7, t, "degen", _ctx(), ("x", "y"), "d1"))
    assert a["top_text"] == "degen top" and a["template_id"] == "this-is-fine" and a["image_url"] == t["image_url"]
    assert a["tone"] == "degen" and a["ai_generated"] and a["remixes_left_today"] == 1
    again = asyncio.run(meme_ai.remix(7, t, "degen", _ctx(), ("x", "y"), "d1"))
    assert again["cached"] and again["id"] == a["id"] and calls == ["degen"]  # repeat costs nothing
    s = asyncio.run(meme_ai.remix(7, t, "sarcastic", _ctx(), ("x", "y"), "d1"))  # model fails -> tone template
    assert s["model"] == meme_ai.RULE_LABEL and s["top_text"].startswith("Oh great, SOL") and not s["ai_generated"]
    n = asyncio.run(meme_ai.remix(7, t, "analyst", _ctx(), ("x", "y"), "d1"))  # daily cap reached: no model call
    assert calls == ["degen", "sarcastic"] and n["model"] == meme_ai.RULE_LABEL and "Fear & Greed 18" in n["top_text"]
    assert {"top", "bottom", "image", "match_reason"} <= set(n)  # same card shape as other memes


def test_remix_endpoint_validation_library_template_and_votes(client, monkeypatch):
    h = _login(client)

    async def llm(template, tone, ctx, before):
        raise RuntimeError("offline")
    monkeypatch.setattr(meme_ai, "_remix_llm", llm)
    r = client.post("/api/memes/remix", json={"template_id": "lib:hodl-success", "tone": "analyst",
                                               "top_text": "a", "bottom_text": "b"}, headers=h)
    assert r.status_code == 200 and r.json()["title"] == "Success Kid" and r.json()["trace"]["model_used"] == "rule-fallback"
    m = r.json()
    v = client.post("/api/dashboard/vote", json={"section": "meme", "item_id": m["id"], "vote": 1,
                                                 "item": {"top": m["top"], "bottom": m["bottom"], "tone": m["tone"],
                                                          "coins": m["coins"]}}, headers=h)
    assert v.status_code == 200
    assert client.post("/api/memes/remix", json={"template_id": "nope", "tone": "degen"}, headers=h).status_code == 404
    assert client.post("/api/memes/remix", json={"template_id": "this-is-fine", "tone": "angry"}, headers=h).status_code == 422
    assert client.post("/api/memes/remix", json={"template_id": "this-is-fine", "x": 1}, headers=h).status_code == 422
    assert client.post("/api/memes/remix", json={"template_id": "this-is-fine"}).status_code == 401


def test_simulated_429_serves_stale_cache_then_expires(monkeypatch):
    tools._cache.clear(); tools.reset_simulated_429()
    url, params = f"{tools.COINGECKO_BASE}/simple/price", {"ids": "bitcoin", "vs_currencies": "usd"}
    hits = []

    class Client:
        async def get(self, u, params=None, headers=None):
            hits.append(u)
            return httpx.Response(200, json={"bitcoin": {"usd": 45000}}, request=httpx.Request("GET", u))
    monkeypatch.setattr(tools, "_get_client", lambda: Client())
    assert asyncio.run(tools._fetch(url, params, 60))["bitcoin"]["usd"] == 45000 and len(hits) == 1
    assert tools.simulate_429(500) == pytest.approx(60, abs=1)  # capped at 60 s
    tools._cache._data[f"{url}?{sorted(params.items())}"] = (time.monotonic() - 999, {"bitcoin": {"usd": 45000}})
    assert asyncio.run(tools._fetch(url, params, 60))["bitcoin"]["usd"] == 45000  # stale, not invented
    assert len(hits) == 1 and tools.TELEMETRY[tools.COINGECKO_HOST]["last_error"].endswith("(simulated drill)")
    with pytest.raises(tools.MarketDataError):  # nothing cached for this one: an honest error, never a guess
        asyncio.run(tools._fetch(url, {"ids": "solana", "vs_currencies": "usd"}, 60))
    tools.SIMULATED_429[tools.COINGECKO_HOST] = time.monotonic() - 1  # time runs out
    assert tools.simulated_429_left() == 0 and tools.COINGECKO_HOST not in tools.SIMULATED_429
    asyncio.run(tools._fetch(url, params, 60))
    assert len(hits) == 2  # back to the real provider by itself
    tools._cache.clear()


def test_drill_endpoints_permissions_probe_and_pulse(client, monkeypatch):
    async def fake_fetch(url, params, ttl, headers=None, as_json=True):
        if tools.simulated_429_left() > 0:
            return {"bitcoin": {"usd": 44000}}
        return {"bitcoin": {"usd": 44000}}
    h = _login(client)
    assert client.post("/api/system/simulate-429", headers=h).status_code == 403  # a normal user cannot
    monkeypatch.setattr(main, "_may_drill", lambda user: True)
    monkeypatch.setattr(tools, "_fetch", fake_fetch)
    monkeypatch.setattr(tools, "cache_age", lambda url, params: 5.0)
    r = client.post("/api/system/simulate-429", headers=h).json()
    assert r["active"] and 0 < r["seconds_left"] <= 60
    probe = client.get("/api/system/price-probe").json()
    assert probe["stale"] is True and probe["price_usd"] == 44000 and "stale" in probe["source"]
    pulse = client.get("/api/system/pulse").json()
    ids = [c["id"] for c in pulse["components"]]
    assert ids == ["cloudflare_proxy", "render_api", "database", "coingecko_cache", "news_feeds", "llm_router"]
    cg = next(c for c in pulse["components"] if c["id"] == "coingecko_cache")
    assert cg["status"] == "degraded" and pulse["simulation"]["active"]
    assert client.delete("/api/system/simulate-429", headers=h).json()["active"] is False
    assert client.get("/api/system/price-probe").json()["stale"] is False
    assert client.post("/api/system/simulate-429").status_code == 401


def test_pulse_does_not_touch_db_unless_asked(client, monkeypatch):
    calls = []
    monkeypatch.setattr(main, "_check_db_session", lambda: calls.append(1))
    client.get("/api/system/pulse")
    assert calls == []
    client.get("/api/system/pulse?check_db=true")
    assert calls == [1]
