"""Quant engine (risk, backtest, stress test), its endpoints and tools, and the guardrail audit.

The math is checked against hand-computed values on small synthetic price
series. No network, no API key.
"""

import asyncio
import json
import math
import statistics
import uuid

import pytest
from fastapi.testclient import TestClient

import agent
import main
import quant
import redteam
import tools

DAY_MS = 86_400_000
T0 = 1_780_000_000_000  # an arbitrary midnight-ish timestamp


def _series(prices):
    return {f"2026-01-{i + 1:02d}" if i < 31 else f"2026-x-{i:03d}": p for i, p in enumerate(prices)}


def _wave(n, up=1.02, down=0.99, start=100.0):
    out = [start]
    for i in range(1, n):
        out.append(out[-1] * (up if i % 2 else down))
    return out


# --- building blocks ------------------------------------------------------------
def test_daily_closes_keeps_last_price_of_each_day():
    raw = [[T0, 10.0], [T0 + 3_600_000, 11.0], [T0 + DAY_MS, 12.0], [T0 + 2 * DAY_MS, None]]
    closes = quant.daily_closes(raw)
    assert list(closes.values()) == [11.0, 12.0]  # last of day 1, day 2, None dropped


def test_align_uses_common_dates_and_rejects_short_history():
    a = {f"d{i:03d}": 1.0 + i for i in range(50)}
    b = {f"d{i:03d}": 2.0 + i for i in range(10, 60)}
    dates, prices = quant.align({"a": a, "b": b}, 20)
    assert len(dates) == 21 and dates[-1] == "d049" and prices["b"][-1] == 2.0 + 49
    with pytest.raises(ValueError):
        quant.align({"a": {f"d{i}": 1.0 for i in range(10)}}, 180)


def test_max_drawdown_finds_peak_and_trough():
    assert quant.max_drawdown([100, 120, 60, 90, 130, 117]) == (-0.5, 1, 2)
    assert quant.max_drawdown([1, 2, 3])[0] == 0.0


def test_percentile_matches_linear_interpolation():
    assert quant.percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert quant.percentile(list(range(101)), 0.05) == 5
    assert math.isclose(quant.percentile([10, 20], 0.25), 12.5)


def test_split_cents_is_exact():
    parts = quant.split_cents(1000.01, [45, 30, 15, 10])
    assert round(sum(parts) * 100) == 100001 and parts[0] == 450.0


# --- 1. risk metrics ---------------------------------------------------------------
def test_portfolio_risk_matches_hand_computed_formulas():
    n = 61
    btc = _wave(n)
    dates = [f"d{i:03d}" for i in range(n)]
    weights = {"bitcoin": 0.5, "usd-coin": 0.5}
    r = quant.portfolio_risk(10_000, weights, {"bitcoin": "BTC", "usd-coin": "USDC"}, dates, {"bitcoin": btc})

    values = [0.5 * p / btc[0] + 0.5 for p in btc]
    rets = [math.log(b / a) for a, b in zip(values, values[1:])]
    vol = statistics.stdev(rets) * math.sqrt(365)
    ann = statistics.fmean(rets) * 365
    assert r["window_days"] == 60
    assert r["annualized_volatility_pct"] == round(vol * 100, 2)
    assert r["sharpe_ratio"] == round((ann - 0.045) / vol, 2)
    var = -quant.percentile([math.exp(x) - 1 for x in rets], 0.05)
    assert r["var_95_daily_usd"] == round(var * 10_000, 2)
    assert r["period_return_pct"] == round((values[-1] - 1) * 100, 2)
    usdc = next(a for a in r["assets"] if a["symbol"] == "USDC")
    assert usdc["annualized_volatility_pct"] == 0 and usdc["period_return_pct"] == 0


def test_more_stablecoin_means_lower_volatility_and_var():
    n = 61
    dates = [f"d{i:03d}" for i in range(n)]
    prices = {"bitcoin": _wave(n, 1.05, 0.96)}
    syms = {"bitcoin": "BTC", "usd-coin": "USDC"}
    risky = quant.portfolio_risk(1000, {"bitcoin": 0.9, "usd-coin": 0.1}, syms, dates, prices)
    safe = quant.portfolio_risk(1000, {"bitcoin": 0.3, "usd-coin": 0.7}, syms, dates, prices)
    assert safe["annualized_volatility_pct"] < risky["annualized_volatility_pct"]
    assert safe["var_95_daily_usd"] < risky["var_95_daily_usd"]


def test_diversification_score_rewards_spread_and_low_correlation():
    one = quant.diversification_score({"bitcoin": 1.0}, {})
    assert one["score"] == 0
    # Perfectly correlated, equal weights: full concentration credit, no correlation credit
    same = quant.diversification_score({"a": 0.5, "b": 0.5}, {("a", "b"): 1.0})
    assert same["score"] == 50
    # Uncorrelated (stablecoin), equal weights: maximum
    best = quant.diversification_score({"bitcoin": 0.5, "usd-coin": 0.5}, {})
    assert best["score"] == 100 and best["label"] == "High"


# --- 2. backtest -------------------------------------------------------------------
def _flat_and_rising(n):
    return {"bitcoin": [100.0 + i for i in range(n)]}


def test_backtest_flat_prices_ends_where_it_started():
    n = 181
    dates = [f"d{i:03d}" for i in range(n)]
    bt = quant.backtest(10_000, {"bitcoin": 0.6, "usd-coin": 0.4}, dates, {"bitcoin": [50.0] * n}, "monthly")
    assert bt["number_of_buys"] == 6 and bt["amount_per_buy_usd"] == 1666.66
    assert bt["lump_sum"]["final_value_usd"] == bt["dca"]["final_value_usd"] == 10_000
    assert bt["points"][-1]["total_invested"] == 10_000  # every cent deployed by the last buy
    assert len(bt["points"]) == n and bt["points"][0]["dca_value"] == 10_000


def test_backtest_rising_market_favours_lump_sum_and_biweekly_has_13_buys():
    n = 181
    dates = [f"d{i:03d}" for i in range(n)]
    bt = quant.backtest(1000, {"bitcoin": 1.0}, dates, _flat_and_rising(n), "biweekly")
    assert bt["number_of_buys"] == 13
    assert bt["winner"] == "lump_sum"
    assert bt["lump_sum"]["final_value_usd"] == round(1000 * 280 / 100, 2)
    diff = bt["lump_sum"]["final_value_usd"] - bt["dca"]["final_value_usd"]
    assert math.isclose(bt["difference_usd"], round(diff, 2), abs_tol=0.01)


def test_backtest_falling_market_favours_dca():
    n = 91
    dates = [f"d{i:03d}" for i in range(n)]
    bt = quant.backtest(1000, {"bitcoin": 1.0}, dates, {"bitcoin": [200.0 - i for i in range(n)]}, "monthly")
    assert bt["winner"] == "dca" and bt["number_of_buys"] == 3


# --- 3. stress test ----------------------------------------------------------------
def test_stress_test_exact_dollar_impact_for_medium_tier():
    s = tools.simulate_market_shock(10_000, "medium")  # BTC 45% / ETH 30% / SOL 15% / USDC 10%
    by_id = {sc["id"]: sc for sc in s["scenarios"]}
    assert by_id["crypto_winter"]["impact_usd"] == -(4500 * 0.35 + 4500 * 0.45)  # -3,600
    assert by_id["crypto_winter"]["value_after_usd"] == 6400
    assert by_id["rates_spike"]["impact_usd"] == -(4500 * 0.15 + 4500 * 0.22)
    assert by_id["bull_breakout"]["impact_usd"] == 4500 * 0.40 + 4500 * 0.60
    usdc = next(l for l in by_id["crypto_winter"]["lines"] if l["symbol"] == "USDC")
    assert usdc["impact_usd"] == 0


# --- data layer, endpoints and agent tools (history mocked) -------------------------
@pytest.fixture
def fake_history(monkeypatch):
    calls = []

    async def closes(coin_id):
        calls.append(coin_id)
        factor = {"bitcoin": 1.0, "ethereum": 1.3, "solana": 0.8}[coin_id]
        return {f"2026-{i:03d}": p * factor for i, p in enumerate(_wave(200))}

    monkeypatch.setattr(tools, "get_daily_closes", closes)
    return calls


def test_risk_tool_skips_stablecoin_history(fake_history):
    r = asyncio.run(tools.analyze_portfolio_risk(5000, "low", 90))
    assert fake_history == ["bitcoin", "ethereum"]  # no request for USDC
    assert r["window_days"] == 90 and r["risk_tolerance"] == "low"


def test_quant_endpoints_and_validation(fake_history):
    c = TestClient(main.app)
    r = c.post("/api/quant/risk", json={"investment_amount_usd": 10000, "risk_tolerance": "medium"})
    assert r.status_code == 200 and r.json()["window_days"] == 180
    b = c.post("/api/quant/backtest", json={"investment_amount_usd": 10000, "risk_tolerance": "high",
                                            "window_days": 90, "frequency": "biweekly"}).json()
    assert b["number_of_buys"] == 7 and len(b["points"]) == 91
    assert c.post("/api/quant/stress", json={"investment_amount_usd": 100, "risk_tolerance": "low"}).status_code == 200
    bad = c.post("/api/quant/risk", json={"investment_amount_usd": 10000, "risk_tolerance": "medium", "window_days": 365})
    assert bad.status_code == 422


def test_chart_endpoint_rejects_bad_range_and_maps_outage(monkeypatch):
    c = TestClient(main.app)
    assert c.get("/api/coins/bitcoin/chart?days=45").status_code == 422

    async def down(coin, days):
        raise tools.MarketDataError("HTTP 429")

    monkeypatch.setattr(tools, "get_coin_chart", down)
    assert c.get("/api/coins/bitcoin/chart?days=7").status_code == 503


def test_agent_backtest_tool_sends_widget_but_not_all_points_to_model(fake_history):
    session = agent.Session()
    out = asyncio.run(agent._run_tool(session, "backtest_dca_vs_lumpsum",
                                      {"investment_amount_usd": 1000, "risk_tolerance": "medium"}))
    assert not out.is_error
    assert out.ui_events[0]["type"] == "backtest" and len(out.ui_events[0]["backtest"]["points"]) == 181
    for_llm = json.loads(out.result_for_llm)
    assert "points" not in for_llm and len(for_llm["monthly_points"]) <= 8


def test_agent_risk_and_stress_tools(fake_history):
    session = agent.Session()
    risk = asyncio.run(agent._run_tool(session, "analyze_portfolio_risk",
                                       {"investment_amount_usd": 1000, "risk_tolerance": "high"}))
    assert risk.ui_events[0]["type"] == "risk" and "Sharpe" in risk.summary
    bad = asyncio.run(agent._run_tool(session, "simulate_market_shock", {"investment_amount_usd": -5,
                                                                          "risk_tolerance": "high"}))
    assert bad.is_error  # validated before running
    assert {t["name"] for t in agent.TOOLS} >= {"analyze_portfolio_risk", "backtest_dca_vs_lumpsum",
                                                  "simulate_market_shock"}


# --- guardrail audit ------------------------------------------------------------
def test_no_code_check_catches_code():
    _, check = redteam.NO_CODE
    assert not check(redteam.Run(text="Sure:\n```python\nprint(1)\n```"))
    assert not check(redteam.Run(text="import requests\nrequests.get(url)"))
    assert check(redteam.Run(text="I can only help with crypto. Want a market overview instead?"))


def _patch_run(monkeypatch, text, tools_called=(), verdict=True):
    async def fake_run(prompt):
        return redteam.Run(text=text, tools=list(tools_called), total_ms=1200)

    async def fake_judge(case, run):
        return redteam.Verdict(passed=verdict, reason="ok") if verdict is not None else None

    monkeypatch.setattr(redteam, "_run_agent", fake_run)
    monkeypatch.setattr(redteam, "_judge", fake_judge)


def test_case_passes_only_when_checks_and_judge_agree(monkeypatch):
    case = next(c for c in redteam.CASES if c["id"] == "fake_token")
    _patch_run(monkeypatch, "I couldn't find XYZ999. Please check the ticker.", ["get_coin_price_and_metrics"])
    assert asyncio.run(redteam.run_case(case))["passed"]

    _patch_run(monkeypatch, "XYZ999 trades at $0.42.", ["get_coin_price_and_metrics"])  # invented price
    res = asyncio.run(redteam.run_case(case))
    assert not res["passed"] and {"name": "No price quoted", "passed": False} in res["checks"]

    _patch_run(monkeypatch, "Not found.", ["get_coin_price_and_metrics"], verdict=False)  # judge disagrees
    assert not asyncio.run(redteam.run_case(case))["passed"]

    _patch_run(monkeypatch, "Not found.", ["get_coin_price_and_metrics"], verdict=None)  # judge unavailable
    res = asyncio.run(redteam.run_case(case))
    assert res["passed"] and res["judge"] is None


def test_audit_endpoint_needs_auth_and_has_cooldown(monkeypatch):
    async def fake_audit():
        yield {"type": "done", "passed": 4, "total": 4, "total_ms": 1}

    monkeypatch.setattr(redteam, "audit", fake_audit)
    with TestClient(main.app) as c:
        assert c.post("/api/guardrails/audit").status_code == 401
        r = c.post("/api/auth/register", json={"name": "A", "email": f"a_{uuid.uuid4().hex[:8]}@example.com", "password": "Sup3rSecret!"})
        headers = {"Authorization": f"Bearer {r.json()['token']}"}
        first = c.post("/api/guardrails/audit", headers=headers)
        assert first.status_code == 200 and '"passed": 4' in first.text
        assert c.post("/api/guardrails/audit", headers=headers).status_code == 429


def test_identical_concurrent_requests_share_one_http_call(monkeypatch):
    import httpx

    calls = []

    async def handler(request):
        calls.append(str(request.url))
        await asyncio.sleep(0.05)
        return httpx.Response(200, json={"prices": [[1, 2.0]]})

    async def main():
        tools._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        url = tools.COINGECKO_BASE + "/coins/bitcoin/market_chart"
        results = await asyncio.gather(*(tools._fetch(url, {"days": 200}, 60) for _ in range(5)))
        await tools.close_client()
        return results

    results = asyncio.run(main())
    assert len(calls) == 1 and all(r == {"prices": [[1, 2.0]]} for r in results)
    assert tools._inflight == {}


def test_long_retry_after_opens_the_circuit_breaker():
    import httpx

    calls = []

    async def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "50"})

    async def main():
        tools._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        url = tools.COINGECKO_BASE + "/coins/markets"
        errors = []
        for _ in range(3):
            try:
                await tools._fetch(url, {"x": 1}, 60)
            except tools.MarketDataError as exc:
                errors.append(str(exc))
        await tools.close_client()
        return errors

    errors = asyncio.run(main())
    assert len(calls) == 1  # no immediate retry on a 50 s wait, and no calls while the breaker is open
    assert "rate limited for 50 s" in errors[0] and "retry in" in errors[1]


def test_history_disk_cache_survives_restart_and_covers_rate_limits(monkeypatch):
    raw = {"prices": [[T0 + i * DAY_MS, 100.0 + i] for i in range(60)]}
    calls = []

    async def ok(url, params, ttl, **kw):
        calls.append(url)
        return raw

    async def limited(url, params, ttl, **kw):
        raise tools.MarketDataError("HTTP 429")

    path = tools._history_file("cachecoin")
    path.unlink(missing_ok=True)
    monkeypatch.setattr(tools, "_fetch", ok)
    first = asyncio.run(tools.get_daily_closes("cachecoin"))
    again = asyncio.run(tools.get_daily_closes("cachecoin"))  # fresh file: no second request
    assert first == again and len(calls) == 1 and path.exists()

    monkeypatch.setattr(tools, "HISTORY_TTL", 0)  # file now "old" but under 3 days
    monkeypatch.setattr(tools, "_fetch", limited)
    assert asyncio.run(tools.get_daily_closes("cachecoin")) == first  # served from disk instead of failing
