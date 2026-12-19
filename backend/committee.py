"""Deep Committee Analysis: a Bull agent, a Bear agent and a Quant risk agent debate one coin,
then a Chief Synthesizer writes a balanced verdict for this user.

    live data (CoinGecko price, multi-source news + sentiment, Fear & Greed, 90-day history)
        |-- Bull agent   (LLM)   strongest honest upside case, from the data only
        |-- Bear agent   (LLM)   strongest honest downside case, from the data only     (in parallel)
        |-- Quant agent  (code)  volatility, Sharpe, max drawdown, 95% VaR: quant.py, no LLM
        v
    Chief Synthesizer (LLM)      weighs the three for this investor type and risk tolerance

Design choices
- The quant agent is deliberately NOT a model: risk numbers are computed (same engine as the
  Portfolio Simulator), so the debate is anchored in math the LLMs cannot change.
- The LLM agents run on free OpenRouter models (free_llm.py) and answer through structured output (a Pydantic schema), so the UI always gets
  the same fields. Each agent has its own timeout; if a model is unavailable the agent falls
  back to a rule-based case built from the same data, labelled as such. The endpoint never fails
  because one agent did.
- No buy/sell instructions, no price targets: the synthesizer gives a stance on the evidence
  ("Lean Bullish / Balanced / Lean Bearish") plus what to watch, and a fixed NFA disclaimer is
  appended by code, not left to the model.
- Results are cached for 15 minutes per coin + investor profile: repeated clicks cost nothing.
"""

from __future__ import annotations

import asyncio
import os
import logging
import time
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

import free_llm
import news_aggregator
import quant
import tools

logger = logging.getLogger("advisor.committee")

RETRY_S = float(os.getenv("COMMITTEE_RETRY_S", "3"))
AGENT_TIMEOUT_S = float(os.getenv("COMMITTEE_AGENT_TIMEOUT_S", "45"))
CACHE_TTL_S = 15 * 60
WINDOW_DAYS = 90
DISCLAIMER = ("Educational analysis, not financial advice. Crypto is highly volatile; never invest money "
              "you cannot afford to lose, and do your own research.")
INVESTOR_LABELS = {"hodler": "long-term HODLer", "day_trader": "day trader", "swing_trader": "swing trader",
                   "nft_collector": "NFT collector"}

_cache: dict[tuple, tuple[float, dict[str, Any]]] = {}


class Case(BaseModel):
    headline: str = Field(description="One sentence, max 14 words")
    points: list[str] = Field(description="3 or 4 short evidence points, each citing a number or headline from <data>")
    confidence: int = Field(ge=1, le=5, description="How strong this case is on today's evidence, 1-5")


class Verdict(BaseModel):
    stance: Literal["Lean Bullish", "Balanced", "Lean Bearish"]
    summary: str = Field(description="2-3 sentences weighing bull, bear and quant evidence")
    fit_for_you: str = Field(description="1-2 sentences on how this fits this investor type and risk tolerance")
    watch: list[str] = Field(description="2-3 concrete things to monitor next")


BULL_SYSTEM = ("You are the BULL analyst on an investment committee. Make the strongest HONEST upside case for "
               "the coin, using ONLY facts and numbers in <data>. Cite numbers. No price targets, no promises, "
               "never tell anyone to buy.")
BEAR_SYSTEM = ("You are the BEAR analyst on an investment committee. Make the strongest HONEST downside case for "
               "the coin: macro headwinds, bearish news, volatility and drawdown risk, using ONLY facts and numbers "
               "in <data>. Cite numbers. No price targets, never tell anyone to sell.")
CHIEF_SYSTEM = ("You chair an investment committee. Weigh the bull case, the bear case and the quant risk report "
                "fairly and give a balanced, educational verdict for THIS investor (type and risk tolerance in "
                "<investor>). Stance describes the evidence, it is not an instruction. Never say buy or sell, never "
                "give price targets, never promise returns. Plain English, no markdown.")


# --- data ------------------------------------------------------------------------------
async def gather_data(coin: str) -> dict[str, Any]:
    coin_id = await tools.resolve_coin_id(coin)
    if not coin_id:
        raise LookupError(f"Unknown coin '{coin}'.")
    snapshot_task = tools.get_coin_price_and_metrics([coin_id])
    results = await asyncio.gather(snapshot_task, tools.get_fear_greed(), news_aggregator.fetch_all(),
                                   tools.get_daily_closes(coin_id), return_exceptions=True)
    snap_res, fg, news, closes = results
    if isinstance(snap_res, Exception) or not snap_res[1]:
        raise tools.MarketDataError("price data unavailable") if isinstance(snap_res, Exception) else LookupError(
            f"No market data for '{coin}'.")
    snap = snap_res[1][0]
    if snap.price_usd is None:  # listed but not traded
        raise LookupError(f"No market price for '{coin}'.")
    symbol = snap.symbol.upper()
    articles = []
    if not isinstance(news, Exception):
        wanted = "DeFi" if symbol in ("UNI", "AAVE") else symbol
        articles = [news_aggregator.public(a) for a in news["articles"] if wanted in a["coins"]][:6]
    return {"coin_id": coin_id, "snapshot": snap.model_dump(), "symbol": symbol,
            "fear_greed": None if isinstance(fg, Exception) else fg.model_dump(),
            "news": articles, "quant": None if isinstance(closes, Exception) else quant_report(coin_id, symbol, closes)}


def quant_report(coin_id: str, symbol: str, closes: dict[str, float]) -> dict[str, Any] | None:
    """The Quant agent: deterministic risk metrics for holding only this coin over WINDOW_DAYS."""
    try:
        dates, prices = quant.align({coin_id: closes}, WINDOW_DAYS)
        r = quant.portfolio_risk(1000.0, {coin_id: 1.0}, {coin_id: symbol}, dates, prices)
    except (ValueError, ZeroDivisionError, quant.statistics.StatisticsError) as exc:
        logger.warning("quant report failed for %s: %s", coin_id, exc)
        return None
    vol, mdd, var = r["annualized_volatility_pct"], r["max_drawdown_pct"], r["var_95_daily_pct"]
    risk_level = "Very high" if vol >= 80 else "High" if vol >= 50 else "Moderate" if vol >= 25 else "Low"
    bullets = [
        f"Annualized volatility {vol:.0f}% ({risk_level.lower()} for a single asset).",
        f"Worst peak-to-trough drop in {r['window_days']} days: -{mdd:.1f}% "
        f"({r['max_drawdown_peak_date']} to {r['max_drawdown_trough_date']}).",
        f"95% one-day VaR: on 1 day in 20, expect to lose more than {var:.1f}% (${r['var_95_daily_usd']:,.0f} per $1,000).",
        (f"Sharpe ratio {r['sharpe_ratio']:.2f} vs a {r['risk_free_rate_pct']:.1f}% risk-free rate: "
         + ("returns did not pay for the risk." if (r["sharpe_ratio"] or 0) < 0.5 else "risk was rewarded in this window."))
        if r["sharpe_ratio"] is not None else "Sharpe ratio not defined (no volatility).",
    ]
    return {"window_days": r["window_days"], "period_return_pct": r["period_return_pct"],
            "annualized_volatility_pct": vol, "sharpe_ratio": r["sharpe_ratio"], "max_drawdown_pct": mdd,
            "var_95_daily_pct": var, "risk_level": risk_level, "points": bullets, "method": r["method"]}


def data_block(data: dict[str, Any]) -> str:
    s = data["snapshot"]
    lines = ["<data>", f"Coin: {s['name']} ({data['symbol']}), market-cap rank #{s.get('market_cap_rank')}",
             f"Price: ${s['price_usd']:,} | 24h change: {s.get('change_24h_pct') or 0:+.2f}% | "
             f"24h volume: ${(s.get('volume_24h_usd') or 0):,.0f} | market cap: ${(s.get('market_cap_usd') or 0):,.0f}"]
    if data["fear_greed"]:
        lines.append(f"Fear & Greed Index: {data['fear_greed']['value']} ({data['fear_greed']['classification']})")
    if data["quant"]:
        q = data["quant"]
        lines.append(f"Quant ({q['window_days']}d): return {q['period_return_pct']:+.1f}%, volatility "
                     f"{q['annualized_volatility_pct']:.0f}%, max drawdown -{q['max_drawdown_pct']:.1f}%, "
                     f"Sharpe {q['sharpe_ratio']}, 95% daily VaR {q['var_95_daily_pct']:.1f}%")
    for a in data["news"]:
        lines.append(f"Headline ({a['source']}, {a['sentiment']}): {a['title']}")
    if not data["news"]:
        lines.append("No coin-specific headlines in the last feed refresh.")
    lines.append("</data>")
    return "\n".join(lines)


# --- rule-based fallbacks (same data, no model) ------------------------------------------
def rule_bull(data: dict[str, Any]) -> Case:
    s, q, fg = data["snapshot"], data["quant"], data["fear_greed"]
    pts = []
    if (s.get("change_24h_pct") or 0) > 0:
        pts.append(f"Up {s['change_24h_pct']:+.2f}% in the last 24 hours.")
    if q and q["period_return_pct"] > 0:
        pts.append(f"Positive {q['window_days']}-day return of {q['period_return_pct']:+.1f}%.")
    if fg and fg["value"] <= 25:
        pts.append(f"Extreme Fear ({fg['value']}/100) has historically been a contrarian zone for long-term buyers.")
    bull_news = [a["title"] for a in data["news"] if a["sentiment"] == "Bullish"]
    pts += [f"Bullish headline: {t}" for t in bull_news[:2]]
    if s.get("market_cap_rank") and s["market_cap_rank"] <= 10:
        pts.append(f"Top-{s['market_cap_rank']} asset by market cap: deep liquidity and broad support.")
    return Case(headline=f"The upside case for {data['symbol']} rests on {len(pts) or 'few'} data points.",
                points=(pts or ["Little positive evidence in today's data."])[:4], confidence=min(5, max(1, len(pts))))


def rule_bear(data: dict[str, Any]) -> Case:
    s, q, fg = data["snapshot"], data["quant"], data["fear_greed"]
    pts = []
    if (s.get("change_24h_pct") or 0) < 0:
        pts.append(f"Down {s['change_24h_pct']:.2f}% in the last 24 hours.")
    if q:
        pts.append(f"Fell as much as -{q['max_drawdown_pct']:.1f}% from a peak in the last {q['window_days']} days.")
        if q["annualized_volatility_pct"] >= 50:
            pts.append(f"Volatility of {q['annualized_volatility_pct']:.0f}% a year means large swings both ways.")
    if fg and fg["value"] <= 45:
        pts.append(f"Sentiment is weak: Fear & Greed {fg['value']} ({fg['classification']}).")
    bear_news = [a["title"] for a in data["news"] if a["sentiment"] == "Bearish"]
    pts += [f"Bearish headline: {t}" for t in bear_news[:2]]
    return Case(headline=f"The downside case for {data['symbol']}: risk is real and measurable.",
                points=(pts or ["Little negative evidence in today's data."])[:4], confidence=min(5, max(1, len(pts))))


def rule_verdict(data: dict[str, Any], bull: Case, bear: Case, profile: dict[str, Any]) -> Verdict:
    diff = bull.confidence - bear.confidence
    stance = "Lean Bullish" if diff >= 2 else "Lean Bearish" if diff <= -2 else "Balanced"
    q = data["quant"]
    risk = profile.get("risk_tolerance") or "unknown"
    who = INVESTOR_LABELS.get(profile.get("investor_type") or "", "investor")
    fit = (f"For a {who} with {risk} risk tolerance, " +
           (f"a {q['max_drawdown_pct']:.0f}% drawdown is the kind of drop to plan for before holding {data['symbol']}."
            if q else "size any position so a 50% drop would not change your plans."))
    return Verdict(stance=stance,
                   summary=f"Bull evidence {bull.confidence}/5 vs bear evidence {bear.confidence}/5 on today's data. "
                           "The quant numbers describe how bumpy the ride has been, not where it goes next.",
                   fit_for_you=fit,
                   watch=["Whether the 24h move holds on volume", "The next Fear & Greed reading",
                          f"New headlines about {data['symbol']}"])


# --- LLM agents --------------------------------------------------------------------------
async def _llm(system: str, user: str, schema: type[BaseModel], client: Any = None) -> BaseModel:
    import agent

    client = client or agent._get_client()
    resp = await client.messages.parse(
        model=agent.MODEL, max_tokens=1500, system=system,
        messages=[{"role": "user", "content": user}], output_format=schema)
    if resp.parsed_output is None:
        raise RuntimeError(f"no structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output


async def _agent(name: str, system: str, user: str, schema, fallback) -> tuple[Any, str]:
    """Free model -> (Claude, only with CLAUDE_FALLBACK=1) -> rule-based, labelled."""
    import agent

    for attempt in range(2):  # free models are sometimes briefly busy: one more try before the rules
        try:
            out = await asyncio.wait_for(_llm(system, user, schema), AGENT_TIMEOUT_S)
            return out, agent.model_label()
        except Exception as exc:  # noqa: BLE001 - the committee still answers, with a labelled fallback
            logger.warning("committee %s agent: free model failed (try %d): %s", name, attempt + 1, exc)
            if attempt == 0 and not isinstance(exc, asyncio.TimeoutError):
                await asyncio.sleep(RETRY_S)
                continue
            break
    if free_llm.claude_fallback_on() and agent.is_free(agent._get_client()):
        try:
            out = await asyncio.wait_for(_llm(system, user, schema, agent._anthropic_client()), AGENT_TIMEOUT_S)
            return out, f"Claude · {agent.MODEL} (paid backup)"
        except Exception as exc:  # noqa: BLE001
            logger.warning("committee %s agent: Claude backup failed: %s", name, exc)
    return fallback(), "Rule-based (AI model unavailable)"


async def run(coin: str, profile: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    key = (coin.strip().lower(), profile.get("investor_type"), profile.get("risk_tolerance"))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_TTL_S:
        return {**hit[1], "cached": True}

    data = await gather_data(coin)
    block = data_block(data)
    (bull, bull_model), (bear, bear_model) = await asyncio.gather(
        _agent("bull", BULL_SYSTEM, block, Case, lambda: rule_bull(data)),
        _agent("bear", BEAR_SYSTEM, block, Case, lambda: rule_bear(data)))

    investor = (f"<investor>type: {INVESTOR_LABELS.get(profile.get('investor_type') or '', 'unknown')}; "
                f"risk tolerance: {profile.get('risk_tolerance') or 'unknown'}; "
                f"horizon: {profile.get('investment_horizon') or 'unknown'}</investor>")
    quant_txt = "\n".join(data["quant"]["points"]) if data["quant"] else "Quant report unavailable."
    chief_in = (f"{block}\n{investor}\n<bull>{bull.model_dump_json()}</bull>\n<bear>{bear.model_dump_json()}</bear>\n"
                f"<quant>{quant_txt}</quant>")
    verdict, chief_model = await _agent("chief", CHIEF_SYSTEM, chief_in, Verdict,
                                        lambda: rule_verdict(data, bull, bear, profile))
    s = data["snapshot"]
    result = {
        "coin": {"id": data["coin_id"], "symbol": data["symbol"], "name": s["name"], "price_usd": s["price_usd"],
                 "change_24h_pct": s.get("change_24h_pct"), "market_cap_rank": s.get("market_cap_rank")},
        "fear_greed": data["fear_greed"],
        "bull": {**bull.model_dump(), "model": bull_model},
        "bear": {**bear.model_dump(), "model": bear_model},
        "quant": data["quant"],
        "verdict": {**verdict.model_dump(), "model": chief_model, "disclaimer": DISCLAIMER},
        "news": data["news"][:4],
        "sources": ["CoinGecko /coins/markets", "CoinGecko daily closes (quant)", "Alternative.me Fear & Greed",
                    "Multi-source news (Cointelegraph / CoinDesk / Decrypt / CryptoPotato / The Defiant)"],
        "generated_at": tools._now_iso(),
        "latency_ms": round((time.monotonic() - started) * 1000),
        "cached": False,
    }
    _cache[key] = (time.monotonic(), result)
    return result
