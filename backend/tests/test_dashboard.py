"""Moveo brief features: email sign-up, onboarding preferences, the Daily Dashboard,
the AI Insight of the Day (free model -> Claude -> rules, cached per day) and votes.

No network: every data source and model provider is replaced with a fake.
"""

import random
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

import dashboard
import database
import main
import tools
from schemas import FearGreed, NewsArticle, Preferences

PREFS = {"interested_assets": ["BTC", "SOL"], "investor_type": "swing_trader", "content_types": ["news", "fun"]}
FAKE_PRICES = {"coins": [
    {"id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "image": None, "price_usd": 44000.0,
     "change_24h_pct": 1.2, "change_7d_pct": -3.4, "sparkline": [1, 2, 3]},
    {"id": "solana", "symbol": "SOL", "name": "Solana", "image": None, "price_usd": 55.0,
     "change_24h_pct": -2.0, "change_7d_pct": 6.5, "sparkline": [3, 2, 1]},
], "source": "fake", "fetched_at": "now"}
FAKE_NEWS = {"articles": [{"id": "n1", "title": "Bitcoin ETF flows", "source": "X", "url": "https://x/1",
                           "summary": "", "published_at": "", "assets": ["BTC"]}],
             "source": "fake", "fetched_at": "now", "fallback": False}
FG = FearGreed(value=22, classification="Extreme Fear", updated_at="now")


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def fake_sources(monkeypatch):
    async def prices(prefs):
        return FAKE_PRICES

    async def news(prefs, limit=6):
        return FAKE_NEWS

    async def fear_greed():
        return FG

    monkeypatch.setattr(dashboard, "get_prices", prices)
    monkeypatch.setattr(dashboard, "get_news", news)
    monkeypatch.setattr(tools, "get_fear_greed", fear_greed)


def _user(client, onboarded=True):
    email = f"d_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"name": "Dana", "email": email, "password": "Sup3rSecret!"})
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    if onboarded:
        assert client.put("/api/profile", json=PREFS, headers=headers).status_code == 200
    return headers


# --- demo account + onboarding -------------------------------------------------
def test_demo_logs_in_with_email_and_has_preferences(client):
    r = client.post("/api/auth/login", json={"identifier": "demo@cryptoadvisor.ai", "password": "Demo1234!"})
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["name"] == "Demo Investor" and user["preferences"]["investor_type"] == "hodler"
    assert user["preferences"]["interested_assets"] == ["BTC", "ETH", "SOL"]


def test_onboarding_answers_are_saved_and_validated(client):
    headers = _user(client, onboarded=False)
    saved = client.put("/api/profile", json=PREFS, headers=headers).json()["preferences"]
    assert saved == PREFS
    assert client.get("/api/auth/me", headers=headers).json()["preferences"] == PREFS  # from the DB
    for bad in ({"interested_assets": ["SHIB"]}, {"interested_assets": []}, {"investor_type": "whale"},
                {"content_types": ["memes"]}):
        assert client.put("/api/profile", json=bad, headers=headers).status_code == 422, bad


def test_dashboard_requires_login_and_onboarding(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard", headers=_user(client, onboarded=False)).status_code == 409


# --- dashboard -----------------------------------------------------------------
def test_dashboard_returns_all_sections(client, fake_sources):
    body = client.get("/api/dashboard", headers=_user(client)).json()
    assert body["prices"]["coins"][0]["symbol"] == "BTC"
    assert body["news"]["articles"][0]["assets"] == ["BTC"]
    assert body["sentiment"]["value"] == 22
    assert body["meme"]["id"] and body["meme"]["image"].startswith("https://")
    assert body["preferences"] == PREFS and body["votes"] == []


def test_one_failing_source_does_not_blank_the_dashboard(client, fake_sources, monkeypatch):
    async def down(prefs):
        raise tools.MarketDataError("CoinGecko: HTTP 429, rate limited for 50 s")

    monkeypatch.setattr(dashboard, "get_prices", down)
    body = client.get("/api/dashboard", headers=_user(client)).json()
    assert "429" in body["prices"]["error"] and body["news"]["articles"]


def test_prices_follow_the_users_assets_in_order(monkeypatch):
    seen = {}

    async def fake_fetch(url, params, ttl, **kw):
        seen.update(params)
        return [{"id": "solana", "symbol": "sol", "name": "Solana", "current_price": 55,
                 "price_change_percentage_24h_in_currency": 1, "price_change_percentage_7d_in_currency": 2,
                 "sparkline_in_7d": {"price": list(range(168))}},
                {"id": "bitcoin", "symbol": "btc", "name": "Bitcoin", "current_price": 44000,
                 "price_change_percentage_24h_in_currency": 3, "price_change_percentage_7d_in_currency": 4,
                 "sparkline_in_7d": {"price": list(range(168))}}]

    monkeypatch.setattr(tools, "_fetch", fake_fetch)
    import asyncio
    out = asyncio.run(dashboard.get_prices(Preferences(**{**PREFS, "interested_assets": ["BTC", "SOL", "DeFi"]})))
    assert seen["ids"] == "aave,bitcoin,solana,uniswap" and seen["sparkline"] == "true"
    assert [c["symbol"] for c in out["coins"]] == ["BTC", "SOL"]  # the user's order, not the API's
    assert len(out["coins"][0]["sparkline"]) == 42 and out["coins"][0]["sparkline"][-1] == 167


def test_news_puts_my_assets_first_and_falls_back_when_feeds_are_down(monkeypatch):
    import asyncio

    import news_aggregator

    arts = [news_aggregator.normalize("Ethereum upgrade lands", "A", "https://a", "", "Wed, 16 Dec 2026 04:00:00 +0000"),
            news_aggregator.normalize("Solana outage resolved", "B", "https://b", "", "Wed, 16 Dec 2026 03:00:00 +0000")]

    async def feed():
        return {"articles": arts, "sources": {"A": {"ok": True}, "B": {"ok": True}}}

    monkeypatch.setattr(news_aggregator, "fetch_all", feed)
    prefs = Preferences(**PREFS)
    out = asyncio.run(dashboard.get_news(prefs))
    assert [a["title"] for a in out["articles"]] == ["Solana outage resolved", "Ethereum upgrade lands"]
    assert out["articles"][0]["assets"] == ["SOL"] and not out["fallback"]
    assert out["source"] == "A + B"

    async def down():
        raise tools.MarketDataError("no news source reachable")

    monkeypatch.setattr(news_aggregator, "fetch_all", down)
    out = asyncio.run(dashboard.get_news(prefs))
    assert out["fallback"] and "Static fallback" in out["source"] and out["articles"]


# --- memes ---------------------------------------------------------------------
# --- AI insight of the day -----------------------------------------------------
def test_insight_uses_the_free_model_and_is_cached_per_day(client, fake_sources, monkeypatch):
    calls = []

    async def free_model(context):
        calls.append(context)
        return "Swing traders: SOL is up 6.5% this week while BTC fell 3.4%. Check volume before acting.", "OpenRouter · fake:free"

    monkeypatch.setattr(dashboard, "_openrouter", free_model)
    headers = _user(client)
    first = client.get("/api/dashboard/insight", headers=headers).json()
    assert first["model"] == "OpenRouter · fake:free" and not first["cached"]
    assert "Swing Trader" in calls[0] and "SOL: $55.0 | 24h -2.0% | 7d +6.5%" in calls[0]
    assert "Extreme Fear" in calls[0] and "Bitcoin ETF flows" in calls[0]

    second = client.get("/api/dashboard/insight", headers=headers).json()
    assert second["cached"] and second["content"] == first["content"] and len(calls) == 1

    # Changing the quiz answers gives a fresh insight the same day
    client.put("/api/profile", json={"investor_type": "hodler"}, headers=headers)
    third = client.get("/api/dashboard/insight", headers=headers).json()
    assert not third["cached"] and len(calls) == 2 and third["id"] == first["id"]  # same row, updated


def test_insight_falls_back_to_claude_then_to_rules(client, fake_sources, monkeypatch):
    async def broken(context):
        raise RuntimeError("quota exceeded")

    async def claude(context):
        return "A calm, educational insight about BTC and SOL for swing traders this week.", "Claude · haiku"

    monkeypatch.setattr(dashboard, "_openrouter", broken)
    monkeypatch.setattr(dashboard, "_claude", claude)
    assert client.get("/api/dashboard/insight", headers=_user(client)).json()["model"] == "Claude · haiku"

    monkeypatch.setattr(dashboard, "_claude", broken)
    out = client.get("/api/dashboard/insight", headers=_user(client)).json()
    assert out["model"].startswith("Rule-based")
    assert "SOL moved +6.5%" in out["content"] and "22/100" in out["content"] and "volume" in out["content"]


# --- votes -----------------------------------------------------------------------
def test_vote_upsert_change_remove_and_snapshot(client):
    from database import SessionLocal
    from models import FeedbackVote

    headers = _user(client)
    item = {"title": "Bitcoin ETF flows", "url": "https://x/1"}
    up = client.post("/api/dashboard/vote", headers=headers,
                     json={"section": "news", "item_id": "n1", "vote": 1, "item": item}).json()
    assert up["vote"] == 1
    client.post("/api/dashboard/vote", headers=headers, json={"section": "news", "item_id": "n1", "vote": -1})
    client.post("/api/dashboard/vote", headers=headers, json={"section": "meme", "item_id": "fry-dip", "vote": 1})
    votes = client.get("/api/dashboard/votes", headers=headers).json()
    assert {(v["section"], v["item_id"], v["vote"]) for v in votes} == {("news", "n1", -1), ("meme", "fry-dip", 1)}

    with SessionLocal() as db:
        row = db.query(FeedbackVote).filter_by(item_id="n1").one()
        assert row.context_snapshot["preferences"] == PREFS and row.context_snapshot["item"] == {}  # 2nd vote sent no item

    client.post("/api/dashboard/vote", headers=headers, json={"section": "news", "item_id": "n1", "vote": 0})
    assert len(client.get("/api/dashboard/votes", headers=headers).json()) == 1
    assert client.get("/api/dashboard/votes", headers=_user(client)).json() == []  # other users see nothing

    for bad in ({"section": "weather", "item_id": "x", "vote": 1}, {"section": "news", "item_id": "x", "vote": 5}):
        assert client.post("/api/dashboard/vote", headers=headers, json=bad).status_code == 422
    assert client.post("/api/dashboard/vote", json={"section": "news", "item_id": "x", "vote": 1}).status_code == 401


def test_downvoted_meme_is_not_served_again(client, fake_sources):
    headers = _user(client)
    for m in dashboard.MEMES[:-1]:
        client.post("/api/dashboard/vote", headers=headers, json={"section": "meme", "item_id": m["id"], "vote": -1})
    for _ in range(5):
        assert client.get("/api/dashboard/meme", headers=headers).json()["id"] == dashboard.MEMES[-1]["id"]


# --- schema upgrade + health -------------------------------------------------------
def test_old_database_gets_new_columns_on_startup(tmp_path, monkeypatch):
    old = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with old.begin() as conn:  # the users table as it was before the dashboard existed
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(32), "
                          "password_hash VARCHAR(255), created_at DATETIME, experience_level VARCHAR(20), "
                          "risk_tolerance VARCHAR(10), investment_horizon VARCHAR(20), advisor_mode VARCHAR(10))"))
        conn.execute(text("INSERT INTO users (username, password_hash, advisor_mode) VALUES ('old', 'x', 'beginner')"))
    monkeypatch.setattr(database, "engine", old)
    database.init_db()
    cols = {c["name"] for c in inspect(old).get_columns("users")}
    assert {"email", "name", "interested_assets", "investor_type", "content_types"} <= cols
    assert {"daily_insights", "feedback_votes"} <= set(inspect(old).get_table_names())
    with old.connect() as conn:
        assert conn.execute(text("SELECT username FROM users")).scalar() == "old"  # data kept
    database.init_db()  # running again is a no-op


def test_health_is_light_and_db_check_is_separate(client):
    body = client.get("/api/health").json()
    assert body["ok"] and body["database"] == "sqlite"
    assert client.get("/api/health/db").json() == {"ok": True, "database": "sqlite"}


def test_insight_moves_past_a_busy_free_model(monkeypatch):
    """Live bug: the insight used its own short model list and gave up, while the chat found a free model."""
    import asyncio
    import json

    import httpx

    import free_llm

    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body["models"][0])
        assert req.headers["Authorization"] == "Bearer test-key"
        if len(seen) == 1:
            return httpx.Response(429, json={"error": {"message": "busy"}})
        answer = "" if len(seen) == 2 else "**HODLers:** a calm week is a good time to review your plan."
        chunk = {"model": seen[-1], "choices": [{"finish_reason": "stop", "delta": {"content": answer}}]}
        return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")

    real = httpx.AsyncClient
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", lambda *a, **kw: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(free_llm, "_slow_until", {})
    text, label = asyncio.run(dashboard._openrouter("context"))
    assert seen == free_llm.FREE_MODELS[:3]  # busy, then empty, then a real answer
    assert text.startswith("HODLers:")  # markdown stripped
    assert label == f"OpenRouter · {seen[2]} (free)"


def test_profile_save_accepts_the_profile_object_as_received(client):
    """Regression: onboarding step 2 sent user.profile back, including preferred_currency,
    and extra="forbid" answered 422 "Extra inputs are not permitted"."""
    r = client.post("/api/auth/register", json={"name": "Risk", "email": "risk@example.com", "password": "Secret123!"})
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    profile = r.json()["user"]["profile"] | {
        "experience_level": "beginner", "investment_horizon": "long_term", "risk_tolerance": "medium"}
    assert profile["preferred_currency"] == "USD"
    saved = client.put("/api/profile", json=profile, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["risk_tolerance"] == "medium"
    # unknown fields are still refused
    assert client.put("/api/profile", json={"is_admin": True}, headers=headers).status_code == 422


# --- insight speed: prewarm, shared task, time limits ---------------------------------
def test_login_prewarms_todays_insight(client, fake_sources, monkeypatch):
    calls = []

    async def free_model(context):
        calls.append(1)
        return "Prewarmed insight written right after login, long enough to be kept.", "OpenRouter · fake (free)"

    headers = _user(client)
    email = client.get("/api/auth/me", headers=headers).json()["email"]
    monkeypatch.setenv("INSIGHT_PREWARM", "1")
    monkeypatch.setattr(dashboard, "_openrouter", free_model)
    assert client.post("/api/auth/login", json={"identifier": email, "password": "Sup3rSecret!"}).status_code == 200
    assert calls == [1]  # written in the background after the login response
    body = client.get("/api/dashboard/insight", headers=headers).json()
    assert body["cached"] is True and body["content"].startswith("Prewarmed")
    assert calls == [1]


def test_hung_free_model_falls_through_fast(client, fake_sources, monkeypatch):
    import asyncio
    import time

    async def hangs(context):
        await asyncio.sleep(30)

    async def claude(context):
        return "Claude stepped in after the free model timed out, with today's numbers.", "Claude · fake"

    monkeypatch.setattr(dashboard, "_openrouter", hangs)
    monkeypatch.setattr(dashboard, "_claude", claude)
    monkeypatch.setitem(dashboard.PROVIDER_TIMEOUT_S, "_openrouter", 0.2)
    started = time.monotonic()
    body = client.get("/api/dashboard/insight", headers=_user(client)).json()
    assert time.monotonic() - started < 5
    assert body["model"] == "Claude · fake" and "TimeoutError" in dashboard.PROVIDER_ERRORS["openrouter"]


def test_rule_based_fallback_is_retried_later(client, fake_sources, monkeypatch):
    import asyncio

    import worker

    from datetime import datetime, timedelta, timezone

    from models import DailyInsight

    async def down(context):
        raise RuntimeError("down")

    async def back(context):
        return "The free model is back and wrote a real insight for today.", "OpenRouter · fake (free)"

    headers = _user(client)
    monkeypatch.setattr(dashboard, "_openrouter", down)
    monkeypatch.setattr(dashboard, "_claude", down)
    first = client.get("/api/dashboard/insight", headers=headers).json()
    assert first["model"] == dashboard.RULE_BASED_LABEL
    # the hourly job does not count a rules-only text as done, so it tries the AI again later
    monkeypatch.setitem(worker._state, "insight_done", set())
    asyncio.run(worker.precompute_insights())
    with database.SessionLocal() as db:
        uid = db.get(DailyInsight, int(first["id"].split("-")[1])).user_id
    assert (worker._today(), uid) not in worker._state["insight_done"]
    assert client.get("/api/dashboard/insight", headers=headers).json()["cached"] is True  # not hammering

    with database.SessionLocal() as db:  # 11 minutes later...
        row = db.get(DailyInsight, int(first["id"].split("-")[1]))
        row.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        db.commit()
    monkeypatch.setattr(dashboard, "_openrouter", back)
    again = client.get("/api/dashboard/insight", headers=headers).json()
    assert again["cached"] is False and again["model"] == "OpenRouter · fake (free)"
    asyncio.run(worker.precompute_insights())
    assert (worker._today(), uid) in worker._state["insight_done"]
