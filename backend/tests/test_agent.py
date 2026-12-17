"""Offline tests for the agent loop: no network, no API key.

A fake Claude client replays scripted responses, and the CoinGecko functions
are replaced with stubs. This checks the parts we own: the tool loop,
argument validation, session state and the events sent to the UI.

Run:  python -m pytest -q
"""

import agent
import tools
from fakes import FakeClient, collect, msg, text, tool_use
from schemas import CoinSnapshot

BTC = CoinSnapshot(id="bitcoin", symbol="BTC", name="Bitcoin", price_usd=50000.0, change_24h_pct=1.5)


def setup(monkeypatch, scripted):
    client = FakeClient(scripted)
    monkeypatch.setattr(agent, "_client", client)

    async def fake_prices(coin_ids):
        return {"source": "stub", "coins": [BTC.model_dump()], "not_found": []}, [BTC]

    monkeypatch.setattr(tools, "get_coin_price_and_metrics", fake_prices)
    return client


def test_tool_loop_fetches_data_and_streams_answer(monkeypatch):
    client = setup(monkeypatch, [
        msg([tool_use("t1", "get_coin_price_and_metrics", {"coin_ids": ["BTC"]})], "tool_use"),
        msg([text("BTC is **$50,000**.")], "end_turn"),
    ])
    session = agent.Session()
    events = collect(agent, session, "price of btc?")
    types = [e["type"] for e in events]

    assert types == ["tool_start", "coins", "tool_end", "text", "followups", "trace", "done"]
    tr = events[5]["trace"]  # "How I got this"
    assert set(tr) == {"model_used", "model_label", "tools_called", "total_latency_ms", "estimated_cost_usd", "cache_hit"}
    assert tr["tools_called"][0]["name"] == "get_coin_price_and_metrics" and tr["tools_called"][0]["status"] == "ok"
    assert tr["tools_called"][0]["latency_ms"] >= 0 and tr["cache_hit"] is False
    assert events[2]["ok"] is True
    assert events[2]["summary"] == "Fetched live BTC prices"
    assert "bitcoin" in session.referenced_coins
    # second request carried the tool_result back to Claude
    last_user = client.requests[1]["messages"][-1]
    assert last_user["content"][0]["type"] == "tool_result"
    assert last_user["content"][0]["is_error"] is False
    # history: user, assistant(tool_use), user(tool_result), assistant(text)
    assert [m["role"] for m in session.messages] == ["user", "assistant", "user", "assistant"]


def test_profile_and_mode_are_injected_and_profile_updated_by_tool(monkeypatch):
    client = setup(monkeypatch, [
        msg([tool_use("t1", "update_user_profile", {"risk_tolerance": "low", "experience_level": "beginner"})],
            "tool_use"),
        msg([text("Got it.")], "end_turn"),
    ])
    session = agent.Session()
    events = collect(agent, session, "I'm new and careful", mode="analyst")

    assert session.profile.risk_tolerance == "low"
    assert session.profile.experience_level == "beginner"
    assert session.profile.investment_horizon is None
    assert any(e["type"] == "profile" for e in events)
    context_block = client.requests[0]["messages"][0]["content"][0]["text"]
    assert context_block.startswith("<app_context>")
    assert '"advisor_mode": "analyst"' in context_block


def test_invalid_tool_arguments_go_back_as_error(monkeypatch):
    client = setup(monkeypatch, [
        msg([tool_use("t1", "update_user_profile", {"risk_tolerance": "extreme"})], "tool_use"),
        msg([text("Sorry, which risk level?")], "end_turn"),
    ])
    session = agent.Session()
    events = collect(agent, session, "max risk")

    assert session.profile.risk_tolerance is None
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["ok"] is False
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "invalid arguments" in result["content"]


def test_market_outage_is_reported_not_invented(monkeypatch):
    client = setup(monkeypatch, [
        msg([tool_use("t1", "get_top_market_coins", {"limit": 5})], "tool_use"),
        msg([text("Live data is temporarily unavailable.")], "end_turn"),
    ])

    async def down(limit=10):
        raise tools.MarketDataError("HTTP 429")

    monkeypatch.setattr(tools, "get_top_market_coins", down)
    session = agent.Session()
    collect(agent, session, "top coins?")
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "unavailable" in result["content"]


def test_parallel_tool_calls_return_in_one_message(monkeypatch):
    client = setup(monkeypatch, [
        msg([
            tool_use("a", "get_coin_price_and_metrics", {"coin_ids": ["BTC"]}),
            tool_use("b", "update_user_profile", {"investment_horizon": "long_term"}),
        ], "tool_use"),
        msg([text("Done.")], "end_turn"),
    ])
    session = agent.Session()
    collect(agent, session, "x")
    results = client.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b"]


def test_api_failure_rolls_back_the_turn(monkeypatch):
    setup(monkeypatch, [])

    def boom(**kwargs):
        raise RuntimeError("network down")

    agent._client.beta.messages.stream = boom
    session = agent.Session()
    events = collect(agent, session, "hello")
    assert events[-1]["type"] == "error"
    assert session.messages == []  # history left clean for the next turn


def test_onboarding_answers_reach_the_advisor_context():
    """The advisor should not re-ask what the onboarding quiz already collected."""
    import json

    import agent

    session = agent.Session()
    session.preferences = {"first_name": "Dana", "interested_assets": ["BTC", "SOL", "DeFi"],
                           "investor_type": "nft_collector", "content_types": ["news"]}
    turn = agent._user_turn(session, "Help me build a crypto portfolio strategy that fits me", "beginner")
    context = json.loads(turn["content"][0]["text"].removeprefix("<app_context>").removesuffix("</app_context>"))
    assert context["dashboard_preferences"]["investor_type"] == "nft_collector"
    assert "Never ask for it again" in agent.SYSTEM_PROMPT
