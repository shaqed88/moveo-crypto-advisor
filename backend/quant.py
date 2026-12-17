"""Quantitative risk engine: pure, deterministic math (no I/O, no LLM).

Every risk number the app shows (volatility, Sharpe, drawdown, VaR,
diversification, backtests, stress tests) is computed here from historical
CoinGecko prices. The LLM only explains the results, it never estimates them.

Conventions (stated once, used everywhere)
- Crypto trades every day, so a year is 365 days (not 252 like stocks).
- The portfolio is buy-and-hold: weights are set on day 0 and then drift
  with prices (no rebalancing), which is what a real investor holds.
- Stablecoins (USDC) are modelled as exactly $1: zero return and zero
  volatility. This saves an API call per request and ignores depeg risk,
  which the advisor mentions in words instead.
- Daily returns are log returns, ln(V_t / V_t-1): they add up over time,
  which keeps the annualization simple.
"""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone
from typing import Iterable

RISK_FREE_RATE = 0.045  # annual, roughly short-term US Treasury yield
DAYS_PER_YEAR = 365
Z_95 = 1.6449  # one-sided 95% quantile of the standard normal distribution
STABLECOINS = {"usd-coin", "tether", "dai"}

# Prices as {coin_id: [price on day 0, day 1, ...]} after alignment.
PriceTable = dict[str, list[float]]


# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------
def daily_closes(raw_prices: Iterable[list[float]]) -> dict[str, float]:
    """CoinGecko [[ms, price], ...] -> {"YYYY-MM-DD": last price of that UTC day}.
    The last point of the day wins, so today's entry is the current price."""
    out: dict[str, float] = {}
    for ms, price in raw_prices:
        if price is None or price <= 0:
            continue
        out[datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")] = float(price)
    return out


def align(series: dict[str, dict[str, float]], window_days: int) -> tuple[list[str], PriceTable]:
    """Keep only the dates every coin has, then the last window_days + 1 of them
    (window_days returns need window_days + 1 prices)."""
    common = sorted(set.intersection(*(set(s) for s in series.values()))) if series else []
    if len(common) < 31:
        raise ValueError("not enough overlapping price history (need at least 30 days)")
    dates = common[-(window_days + 1):]
    return dates, {cid: [s[d] for d in dates] for cid, s in series.items()}


def price_path(coin_id: str, prices: PriceTable, n: int) -> list[float]:
    """The coin's price series, or a flat $1 line for a stablecoin."""
    return [1.0] * n if coin_id in STABLECOINS else prices[coin_id]


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------
def log_returns(values: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(values, values[1:])]


def portfolio_values(weights: dict[str, float], prices: PriceTable, n: int, amount: float = 1.0) -> list[float]:
    """Buy-and-hold value path: units bought on day 0, then marked to market daily."""
    units = {cid: amount * w / price_path(cid, prices, n)[0] for cid, w in weights.items()}
    return [sum(u * price_path(cid, prices, n)[t] for cid, u in units.items()) for t in range(n)]


def max_drawdown(values: list[float]) -> tuple[float, int, int]:
    """Largest peak-to-trough fall, as (fraction <= 0, peak index, trough index)."""
    peak_i, worst, worst_peak, worst_trough = 0, 0.0, 0, 0
    for i, v in enumerate(values):
        if v > values[peak_i]:
            peak_i = i
        dd = v / values[peak_i] - 1
        if dd < worst:
            worst, worst_peak, worst_trough = dd, peak_i, i
    return worst, worst_peak, worst_trough


def percentile(data: list[float], q: float) -> float:
    """Linear-interpolated percentile (same as numpy's default), q in [0, 1]."""
    s = sorted(data)
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def split_cents(amount: float, percents: list[int]) -> list[float]:
    """Split an amount by whole percentages to the cent; the last part takes the remainder."""
    total = round(amount * 100)
    parts, used = [], 0
    for i, pct in enumerate(percents):
        cents = total - used if i == len(percents) - 1 else round(total * pct / 100)
        used += cents
        parts.append(cents / 100)
    return parts


# ---------------------------------------------------------------------------
# 1. Portfolio risk & Sharpe analytics
# ---------------------------------------------------------------------------
def diversification_score(weights: dict[str, float], corr: dict[tuple[str, str], float]) -> dict:
    """0-100, half from concentration and half from correlation.

    - Concentration: the effective number of assets, 1 / sum(w^2) (the inverse
      Herfindahl index), scaled so 1 asset = 0 and N equal weights = 1.
    - Correlation: 1 - the weight-averaged pairwise correlation. Assets that
      move together (crypto usually does) add little protection. A stablecoin
      has zero correlation with everything.
    """
    ids = list(weights)
    n = len(ids)
    n_eff = 1 / sum(w * w for w in weights.values())
    concentration = (n_eff - 1) / (n - 1) if n > 1 else 0.0

    num = den = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            a, b = ids[i], ids[j]
            pair_w = weights[a] * weights[b]
            rho = 0.0 if a in STABLECOINS or b in STABLECOINS else corr.get((a, b), corr.get((b, a), 0.0))
            num += pair_w * rho
            den += pair_w
    avg_corr = num / den if den else 1.0
    corr_part = min(max(1 - avg_corr, 0.0), 1.0)

    score = round(100 * (0.5 * concentration + 0.5 * corr_part))
    label = "High" if score >= 70 else "Moderate" if score >= 40 else "Low"
    return {"score": score, "label": label, "effective_assets": round(n_eff, 2),
            "weighted_avg_correlation": round(avg_corr, 3)}


def portfolio_risk(amount: float, weights: dict[str, float], symbols: dict[str, str],
                   dates: list[str], prices: PriceTable) -> dict:
    """All risk metrics for a buy-and-hold portfolio over the aligned window.
    weights: {coin_id: fraction}, summing to 1."""
    n = len(dates)
    values = portfolio_values(weights, prices, n)
    rets = log_returns(values)
    mu, sigma = statistics.fmean(rets), statistics.stdev(rets)

    ann_vol = sigma * math.sqrt(DAYS_PER_YEAR)
    ann_return = mu * DAYS_PER_YEAR  # continuously compounded
    sharpe = (ann_return - RISK_FREE_RATE) / ann_vol if ann_vol else None
    mdd, peak_i, trough_i = max_drawdown(values)

    simple = [math.exp(r) - 1 for r in rets]
    var_hist = -percentile(simple, 0.05)  # the loss exceeded on the worst 5% of days
    var_param = 1 - math.exp(mu - Z_95 * sigma)  # same idea assuming normal returns

    risky = [cid for cid in weights if cid not in STABLECOINS]
    asset_rets = {cid: log_returns(prices[cid]) for cid in risky}
    corr: dict[tuple[str, str], float] = {}
    for i, a in enumerate(risky):
        for b in risky[i + 1:]:
            corr[(a, b)] = statistics.correlation(asset_rets[a], asset_rets[b])

    assets = []
    for cid, w in weights.items():
        path = price_path(cid, prices, n)
        r = log_returns(path)
        vol = statistics.stdev(r) * math.sqrt(DAYS_PER_YEAR) if cid not in STABLECOINS else 0.0
        assets.append({"coin_id": cid, "symbol": symbols[cid], "weight_pct": round(w * 100, 2),
                       "annualized_volatility_pct": round(vol * 100, 2),
                       "period_return_pct": round((path[-1] / path[0] - 1) * 100, 2),
                       "max_drawdown_pct": round(max_drawdown(path)[0] * 100, 2)})

    return {
        "window_days": n - 1,
        "start_date": dates[0],
        "end_date": dates[-1],
        "investment_amount_usd": round(amount, 2),
        "period_return_pct": round((values[-1] - 1) * 100, 2),
        "annualized_return_pct": round(ann_return * 100, 2),
        "annualized_volatility_pct": round(ann_vol * 100, 2),
        "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
        "risk_free_rate_pct": RISK_FREE_RATE * 100,
        "max_drawdown_pct": round(mdd * 100, 2),
        "max_drawdown_peak_date": dates[peak_i],
        "max_drawdown_trough_date": dates[trough_i],
        "var_95_daily_pct": round(var_hist * 100, 2),
        "var_95_daily_usd": round(var_hist * amount, 2),
        "var_95_daily_parametric_usd": round(var_param * amount, 2),
        "diversification": diversification_score(weights, corr),
        "correlations": [{"a": symbols[a], "b": symbols[b], "rho": round(rho, 3)} for (a, b), rho in corr.items()],
        "assets": assets,
        "method": "Buy-and-hold from day 0, daily log returns, 365-day year. VaR = historical 5th percentile "
                  "of daily returns. Stablecoins modelled at exactly $1.",
    }


# ---------------------------------------------------------------------------
# 2. Historical DCA vs. lump-sum backtest
# ---------------------------------------------------------------------------
FREQUENCY_DAYS = {"biweekly": 14, "monthly": 30}


def backtest(amount: float, weights: dict[str, float], dates: list[str], prices: PriceTable,
             frequency: str = "monthly") -> dict:
    """Lump sum: everything on day 0. DCA: equal buys every 14 or 30 days.
    Not-yet-invested DCA cash is counted at face value, so both strategies
    start at the same amount and their lines are directly comparable."""
    n = len(dates)
    step = FREQUENCY_DAYS[frequency]
    buy_days = list(range(0, n - 1, step))
    total_cents = round(amount * 100)
    base = total_cents // len(buy_days)
    buys = [base] * (len(buy_days) - 1) + [total_cents - base * (len(buy_days) - 1)]  # cents, exact

    paths = {cid: price_path(cid, prices, n) for cid in weights}
    lump_units = {cid: amount * w / paths[cid][0] for cid, w in weights.items()}
    dca_units = dict.fromkeys(weights, 0.0)
    invested = 0.0
    points, lump_vals, dca_vals = [], [], []
    buy_iter = dict(zip(buy_days, buys))

    for t, date in enumerate(dates):
        if t in buy_iter:
            spend = buy_iter[t] / 100
            invested += spend
            for cid, w in weights.items():
                dca_units[cid] += spend * w / paths[cid][t]
        lump_v = sum(u * paths[cid][t] for cid, u in lump_units.items())
        dca_v = sum(u * paths[cid][t] for cid, u in dca_units.items()) + (amount - invested)
        lump_vals.append(lump_v)
        dca_vals.append(dca_v)
        points.append({"date": date, "lump_sum_value": round(lump_v, 2), "dca_value": round(dca_v, 2),
                       "total_invested": round(invested, 2)})

    lump_final, dca_final = lump_vals[-1], dca_vals[-1]
    diff = dca_final - lump_final
    return {
        "investment_amount_usd": round(amount, 2),
        "window_days": n - 1,
        "start_date": dates[0],
        "end_date": dates[-1],
        "frequency": frequency,
        "number_of_buys": len(buys),
        "amount_per_buy_usd": buys[0] / 100,
        "lump_sum": {"final_value_usd": round(lump_final, 2),
                     "return_pct": round((lump_final / amount - 1) * 100, 2),
                     "max_drawdown_pct": round(max_drawdown(lump_vals)[0] * 100, 2)},
        "dca": {"final_value_usd": round(dca_final, 2),
                "return_pct": round((dca_final / amount - 1) * 100, 2),
                "max_drawdown_pct": round(max_drawdown(dca_vals)[0] * 100, 2)},
        "winner": "dca" if diff > 0 else "lump_sum" if diff < 0 else "tie",
        "difference_usd": round(abs(diff), 2),
        "points": points,
        "note": "Historical simulation of the past, not a forecast. Fees and slippage are ignored.",
    }


# ---------------------------------------------------------------------------
# 3. Macro stress test (no history needed: an instant shock to today's holdings)
# ---------------------------------------------------------------------------
SCENARIOS: dict[str, dict] = {
    "crypto_winter": {"name": "Crypto Winter", "btc_pct": -35, "alts_pct": -45,
                      "description": "A prolonged bear market: liquidity dries up and altcoins fall harder than BTC."},
    "rates_spike": {"name": "Fed Rate Hike", "btc_pct": -15, "alts_pct": -22,
                    "description": "A surprise rise in interest rates pushes investors out of risky assets."},
    "bull_breakout": {"name": "Bull Run", "btc_pct": 40, "alts_pct": 60,
                      "description": "A risk-on rally: BTC breaks out and higher-beta altcoins outperform."},
}


def shock_for(coin_id: str, scenario: dict) -> int:
    if coin_id in STABLECOINS:
        return 0
    return scenario["btc_pct"] if coin_id == "bitcoin" else scenario["alts_pct"]


def stress_test(lines: list[dict]) -> dict:
    """lines: [{coin_id, symbol, usd}]. Returns every scenario's exact dollar impact."""
    total = round(sum(l["usd"] for l in lines), 2)
    results = []
    for sid, sc in SCENARIOS.items():
        rows, impact_cents = [], 0
        for l in lines:
            pct = shock_for(l["coin_id"], sc)
            cents = round(l["usd"] * 100 * pct / 100)
            impact_cents += cents
            rows.append({"symbol": l["symbol"], "before_usd": l["usd"], "shock_pct": pct,
                         "impact_usd": cents / 100, "after_usd": round(l["usd"] + cents / 100, 2)})
        impact = impact_cents / 100
        results.append({"id": sid, "name": sc["name"], "description": sc["description"],
                        "btc_shock_pct": sc["btc_pct"], "alts_shock_pct": sc["alts_pct"],
                        "impact_usd": impact, "impact_pct": round(impact / total * 100, 2) if total else 0.0,
                        "value_after_usd": round(total + impact, 2), "lines": rows})
    return {"portfolio_value_usd": total, "scenarios": results,
            "note": "Instant hypothetical shocks to today's holdings. Stablecoins are assumed to hold $1."}


# ---------------------------------------------------------------------------
# 4. "What-If" stress scenarios (POST /api/quant/stress-test)
#    Per-asset-class shocks: a crash does not hit BTC, ETH, meme coins and exchange
#    tokens equally. Every number here is deterministic Python; the LLM never does this math.
# ---------------------------------------------------------------------------
EXCHANGE_TOKENS = {"binancecoin", "okb", "crypto-com-chain", "leo-token", "kucoin-shares", "bitget-token",
                   "gatechain-token", "huobi-token", "ftx-token"}
MEME_COINS = {"dogecoin", "shiba-inu", "pepe", "bonk", "dogwifcoin", "floki", "brett", "popcat"}


def asset_class(coin_id: str) -> str:
    if coin_id in STABLECOINS:
        return "stable"
    if coin_id in ("bitcoin", "wrapped-bitcoin"):
        return "btc"
    if coin_id in ("ethereum", "staked-ether", "weth"):
        return "eth"
    if coin_id in EXCHANGE_TOKENS:
        return "exchange"
    if coin_id in MEME_COINS:
        return "meme"
    return "alt"


# shocks: % change per asset class. overshoot: how far the path typically falls below the
# settled level before stabilising (an assumption, stated in the response).
WHAT_IF: dict[str, dict] = {
    "btc_drop_30": {
        "name": "BTC −30%", "icon": "📉", "overshoot": 1.2,
        "description": "Bitcoin falls 30%. Higher-beta coins usually fall harder than BTC itself.",
        "shocks": {"btc": -30, "eth": -38, "alt": -45, "meme": -55, "exchange": -40, "stable": 0}},
    "rate_hike_shock": {
        "name": "Rate-hike shock", "icon": "🏦", "overshoot": 1.15,
        "description": "A surprise interest-rate hike pulls money out of risky assets across the board.",
        "shocks": {"btc": -12, "eth": -16, "alt": -22, "meme": -30, "exchange": -18, "stable": 0}},
    "exchange_collapse": {
        "name": "Exchange collapse", "icon": "🏚", "overshoot": 1.3,
        "description": "A major exchange fails (FTX-style): its own token is wiped out and trust drains from the market.",
        "shocks": {"btc": -22, "eth": -28, "alt": -35, "meme": -45, "exchange": -70, "stable": 0}},
    "altcoin_winter": {
        "name": "Altcoin winter", "icon": "❄", "overshoot": 1.1,
        "description": "Capital rotates into BTC: Bitcoin dips a little, altcoins and meme coins bleed for months.",
        "shocks": {"btc": -10, "eth": -35, "alt": -60, "meme": -75, "exchange": -50, "stable": 0}},
}

DEMO_PORTFOLIO = [  # used when the user has no saved portfolio: the medium-risk split of $10,000
    {"coin_id": "bitcoin", "symbol": "BTC", "usd": 4500.0},
    {"coin_id": "ethereum", "symbol": "ETH", "usd": 3000.0},
    {"coin_id": "solana", "symbol": "SOL", "usd": 1500.0},
    {"coin_id": "usd-coin", "symbol": "USDC", "usd": 1000.0},
]


def what_if(scenario_id: str, lines: list[dict]) -> dict:
    """lines: [{coin_id, symbol, usd}]. Exact cents; raises KeyError for an unknown scenario."""
    sc = WHAT_IF[scenario_id]
    before_cents = sum(round(l["usd"] * 100) for l in lines)
    rows, delta_cents = [], 0
    for l in lines:
        cls = asset_class(l["coin_id"])
        pct = sc["shocks"][cls]
        usd_cents = round(l["usd"] * 100)
        change = round(usd_cents * pct / 100)
        delta_cents += change
        rows.append({"symbol": l["symbol"], "coin_id": l["coin_id"], "asset_class": cls, "shock_pct": pct,
                     "before_usd": usd_cents / 100, "after_usd": (usd_cents + change) / 100,
                     "delta_usd": change / 100})
    before, after = before_cents / 100, (before_cents + delta_cents) / 100
    delta_pct = round(delta_cents / before_cents * 100, 2) if before_cents else 0.0
    worst = min(rows, key=lambda r: (r["delta_usd"], r["shock_pct"])) if rows else None
    est_mdd = round(min(abs(min(delta_pct, 0.0)) * sc["overshoot"], 100.0), 2)
    return {
        "scenario": {"id": scenario_id, "name": sc["name"], "icon": sc["icon"], "description": sc["description"],
                     "shocks": sc["shocks"]},
        "before_usd": before, "after_usd": after, "delta_usd": delta_cents / 100, "delta_pct": delta_pct,
        "worst_hit": worst and {k: worst[k] for k in ("symbol", "shock_pct", "delta_usd")},
        "est_max_drawdown_pct": est_mdd,
        "lines": rows,
        "assumptions": (f"Instant shocks by asset class; stablecoins hold $1. Max drawdown assumes the path "
                        f"overshoots the settled loss by {round((sc['overshoot'] - 1) * 100)}% before stabilising."),
    }
