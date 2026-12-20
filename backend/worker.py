"""Background jobs: one in-process APScheduler, started and stopped with the FastAPI app.

  anomaly_scan       every 15 min  Z-score scan of the top 50 coins for unusual 24h moves
  precompute_insights at :05 every hour   writes today's "AI Insight of the Day" ahead of time for
                                          the demo account and recently active users

Why in-process (and not a separate worker service): Render's free plan runs one web service.
The keepalive cron keeps it awake, so the scheduler runs reliably; max_instances=1 and
coalesce=True mean a slow run is never doubled up.

Why it is careful with the database: the Neon free plan bills compute while the database is
awake, and it sleeps after 5 idle minutes. So the scanner keeps alerts in memory and writes a row
only for a NEW alert (a coin/kind/day it has not stored yet), and the insight job remembers which
users are already done today and skips the database for them.

Z-score anomaly detection (cross-sectional)
  For each of the top 50 coins:  z = (x - mean) / stdev  across the 50, for
    - price_move:   the 24h % change           -> "moved far more than the rest of the market"
    - volume_spike: log(24h volume / market cap) -> "traded far more than usual for its size"
  |z| >= Z_THRESHOLD flags it. A price flag also needs |change| >= MIN_MOVE_PCT, so a
  quiet market (everything within +-1%) does not produce alerts out of noise. Stablecoins are
  skipped: they are supposed to not move.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

import news_aggregator
import tools
from database import SessionLocal
from models import AnomalyAlert, DailyInsight

logger = logging.getLogger("advisor.worker")

Z_THRESHOLD = 2.5
MIN_MOVE_PCT = 5.0
SCAN_UNIVERSE = 50
STABLE_SYMBOLS = {"USDT", "USDC", "DAI", "USDE", "FDUSD", "TUSD", "USDS", "PYUSD", "USD1", "BUIDL", "USDTB"}

_state: dict[str, Any] = {"last_scan_at": None, "last_error": None, "alerts": [], "stored": set(),
                          "insight_done": set(), "runs": {"anomaly_scan": 0, "precompute_insights": 0},
                          "explained": {}, "explain_budget": ["", 0]}
_scheduler = None
_scan_lock = asyncio.Lock()  # the scheduler and the API never explain the same alert twice
RULE_LABEL = "Rule-based (news cross-check)"
RULE_AFTER_AI_LABEL = "Rule-based (AI model unavailable)"  # an AI call was spent but failed: still counts


# --- pure math (unit-tested) ------------------------------------------------------------
def zscores(values: list[float]) -> list[float]:
    if len(values) < 3:
        return [0.0] * len(values)
    mu, sd = statistics.fmean(values), statistics.pstdev(values)
    return [0.0 if sd == 0 else (v - mu) / sd for v in values]


def detect_anomalies(coins: list[dict[str, Any]], threshold: float = Z_THRESHOLD,
                     min_move_pct: float = MIN_MOVE_PCT) -> list[dict[str, Any]]:
    """coins: [{id, symbol, name, change_24h_pct, volume_24h_usd, market_cap_usd}] -> flagged moves."""
    rows = [c for c in coins if c.get("change_24h_pct") is not None and (c.get("symbol") or "").upper() not in STABLE_SYMBOLS]
    alerts: list[dict[str, Any]] = []
    for c, z in zip(rows, zscores([float(c["change_24h_pct"]) for c in rows])):
        move = float(c["change_24h_pct"])
        if abs(z) >= threshold and abs(move) >= min_move_pct:
            alerts.append({"coin_id": c["id"], "symbol": c["symbol"].upper(), "name": c["name"], "kind": "price_move",
                           "z_score": round(z, 2), "value": round(move, 2),
                           "message": f"{c['name']} {'jumped' if move > 0 else 'fell'} {move:+.1f}% in 24h, "
                                      f"{abs(z):.1f} standard deviations from the top-{len(rows)} average."})
    vol = [c for c in rows if (c.get("volume_24h_usd") or 0) > 0 and (c.get("market_cap_usd") or 0) > 0]
    turnover = [math.log(c["volume_24h_usd"] / c["market_cap_usd"]) for c in vol]
    for c, z in zip(vol, zscores(turnover)):
        if z >= threshold:
            ratio = c["volume_24h_usd"] / c["market_cap_usd"]
            alerts.append({"coin_id": c["id"], "symbol": c["symbol"].upper(), "name": c["name"], "kind": "volume_spike",
                           "z_score": round(z, 2), "value": round(ratio, 4),
                           "message": f"{c['name']} traded {ratio:.0%} of its market cap in 24h, "
                                      f"{z:.1f} standard deviations above the top-{len(vol)} norm."})
    alerts.sort(key=lambda a: abs(a["z_score"]), reverse=True)
    return alerts


# --- jobs -------------------------------------------------------------------------------
def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


async def anomaly_scan() -> list[dict[str, Any]]:
    async with _scan_lock:
        return await _scan()


async def _scan() -> list[dict[str, Any]]:
    _state["runs"]["anomaly_scan"] += 1
    try:
        _, snaps = await tools.get_top_market_coins(SCAN_UNIVERSE)
    except tools.MarketDataError as exc:
        _state["last_error"] = str(exc)
        logger.warning("anomaly scan skipped: %s", exc)
        return _state["alerts"]
    now, day = datetime.now(timezone.utc), _today()
    found = detect_anomalies([s.model_dump() for s in snaps])
    for a in found:
        a["detected_at"], a["day"] = now.isoformat(), day
    _state.update(alerts=found, last_scan_at=now.isoformat(), last_error=None)
    new = [a for a in found if (a["coin_id"], a["kind"], day) not in _state["stored"]]
    if new:  # touch the database only when there is something new to keep
        known = await asyncio.to_thread(_known_today, day)  # survives restarts: no re-explaining after a deploy
        fresh = [a for a in new if (a["coin_id"], a["kind"]) not in known]
        _state["stored"].update((a["coin_id"], a["kind"], day) for a in new if (a["coin_id"], a["kind"]) in known)
        if fresh:
            await explain_all(fresh, day)
            await asyncio.to_thread(_store, fresh, day)
    for a in found:  # the live list carries the stored explanation too
        a.update(_state["explained"].get((a["coin_id"], a["kind"], day), {}))
    return found


# --- anomaly explainer ------------------------------------------------------------------------
EXPLAIN_PER_DAY = int(os.getenv("ANOMALY_EXPLAIN_PER_DAY", "4"))  # LLM calls/day: the free quota is 50
EXPLAIN_TIMEOUT_S = float(os.getenv("ANOMALY_EXPLAIN_TIMEOUT_S", "25"))
EXPLAIN_SYSTEM = (
    "You explain one unusual crypto price move in exactly 2 short sentences for a retail investor. "
    "Use ONLY the numbers and headlines given. If a headline plausibly explains the move, name it and its outlet; "
    "if none clearly does, say 'No clear news catalyst found in the 5 feeds.' Never invent facts, never give advice.")


def rule_explanation(a: dict[str, Any], related: list[dict[str, Any]]) -> str:
    move = f"{a['name']} {'rose' if a['value'] > 0 else 'fell'} {abs(a['value']):.1f}% in 24h"
    if a["kind"] == "volume_spike":
        move = f"{a['name']} traded {a['value']:.0%} of its market cap in 24h"
    if not related:
        return f"{move}, an outlier versus the top coins (z = {a['z_score']}). No clear news catalyst found in the 5 feeds."
    top = related[0]
    more = f" and {len(related) - 1} more related headline(s)" if len(related) > 1 else ""
    return (f"{move}, an outlier versus the top coins (z = {a['z_score']}). The feeds carry \"{top['title']}\" "
            f"({top['source']}){more}: a possible link, not a proven cause.")


async def _llm_explanation(a: dict[str, Any], related: list[dict[str, Any]]) -> tuple[str, str]:
    import agent  # lazy: the agent module is heavy and optional here
    import free_llm

    heads = "\n".join(f"- {r['title']} ({r['source']})" for r in related[:4])
    user = f"<move>{a['message']}</move>\n<headlines>\n{heads}\n</headlines>"
    clients = [agent._get_client()]
    if agent.is_free(clients[0]) and free_llm.claude_fallback_on():
        clients.append(agent._anthropic_client())
    for client in clients:
        try:
            resp = await asyncio.wait_for(client.messages.create(
                model=agent.MODEL, max_tokens=300, system=EXPLAIN_SYSTEM,
                messages=[{"role": "user", "content": user}]), EXPLAIN_TIMEOUT_S)
            text = " ".join(b.text for b in resp.content if b.type == "text").strip()
            if len(text) >= 40:
                return text[:600], agent.model_label(client)
        except Exception as exc:  # noqa: BLE001 - next provider, then the rules
            logger.warning("anomaly explainer: %s", exc)
    raise RuntimeError("no model answered")


async def explain(a: dict[str, Any], articles: list[dict[str, Any]], *, use_llm: bool) -> dict[str, Any]:
    related = news_aggregator.search(articles, news_aggregator.coin_terms(a["symbol"], a["name"]), min_hits=1)[:4]
    related = [{"title": r["title"], "source": r["source"], "url": r["url"]} for r in related]
    text, model, called = rule_explanation(a, related), RULE_LABEL, False
    if related and use_llm:  # no matching news -> no LLM call needed: the honest answer is already known
        called = True
        try:
            text, model = await _llm_explanation(a, related)
        except RuntimeError:
            model = RULE_AFTER_AI_LABEL
    return {"explanation": text, "explanation_model": model, "related_news": related,
            "_llm_called": called}


async def explain_all(alerts: list[dict[str, Any]], day: str) -> None:
    try:
        articles = (await news_aggregator.fetch_all())["articles"]
    except Exception as exc:  # noqa: BLE001 - feeds down: explain from the numbers only
        logger.warning("anomaly explainer: news unavailable: %s", exc)
        articles = []
    if _state["explain_budget"][0] != day:
        _state["explain_budget"] = [day, await asyncio.to_thread(_explained_by_ai, day)]  # survives restarts
        _state["explained"] = {k: v for k, v in _state["explained"].items() if k[2] == day}
    for a in alerts:
        use_llm = a["kind"] == "price_move" and _state["explain_budget"][1] < EXPLAIN_PER_DAY
        info = await explain(a, articles, use_llm=use_llm)
        if info.pop("_llm_called"):  # a failed call costs quota too
            _state["explain_budget"][1] += 1
        a.update(info)
        _state["explained"][(a["coin_id"], a["kind"], day)] = info


def _explained_by_ai(day: str) -> int:
    """AI calls already spent today (failed ones too), so a restart does not reset the daily budget."""
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(AnomalyAlert).where(
            AnomalyAlert.day == day, AnomalyAlert.explanation_model.is_not(None),
            AnomalyAlert.explanation_model != RULE_LABEL)) or 0


def _known_today(day: str) -> set[tuple[str, str]]:
    """Today's alerts already stored WITH an explanation (older rows without one get explained once)."""
    with SessionLocal() as db:
        return {(c, k) for c, k in db.execute(select(AnomalyAlert.coin_id, AnomalyAlert.kind)
                                               .where(AnomalyAlert.day == day, AnomalyAlert.explanation.is_not(None))).all()}


def _store(alerts: list[dict[str, Any]], day: str) -> None:
    with SessionLocal() as db:
        for a in alerts:
            key = (a["coin_id"], a["kind"], day)
            row = db.scalar(select(AnomalyAlert).where(AnomalyAlert.coin_id == a["coin_id"],
                                                       AnomalyAlert.kind == a["kind"], AnomalyAlert.day == day))
            if row is None:
                row = AnomalyAlert(coin_id=a["coin_id"], kind=a["kind"], day=day)
            row.symbol, row.name, row.z_score, row.value, row.message = (a["symbol"], a["name"], a["z_score"],
                                                                         a["value"], a["message"][:300])
            row.explanation = a.get("explanation")
            row.explanation_model = (a.get("explanation_model") or "")[:80] or None
            row.related_news = a.get("related_news")
            row.detected_at = datetime.now(timezone.utc)
            db.add(row)
            _state["stored"].add(key)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()


def recent_alerts(hours: int = 24, limit: int = 10) -> list[dict[str, Any]]:
    """Alerts from the last scan, plus earlier ones today from the database."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with SessionLocal() as db:
        rows = db.scalars(select(AnomalyAlert).where(AnomalyAlert.detected_at >= since)
                          .order_by(AnomalyAlert.detected_at.desc()).limit(50)).all()
    out = {(a["coin_id"], a["kind"]): {**a, "active": True} for a in _state["alerts"]}
    for r in rows:
        out.setdefault((r.coin_id, r.kind), {
            "coin_id": r.coin_id, "symbol": r.symbol, "name": r.name, "kind": r.kind, "z_score": r.z_score,
            "value": r.value, "message": r.message, "day": r.day, "active": False,
            "explanation": r.explanation, "explanation_model": r.explanation_model, "related_news": r.related_news or [],
            "detected_at": (r.detected_at if r.detected_at.tzinfo else r.detected_at.replace(tzinfo=timezone.utc)).isoformat()})
    return sorted(out.values(), key=lambda a: (a["active"], abs(a["z_score"])), reverse=True)[:limit]


async def precompute_insights(limit: int = 25) -> int:
    """Write today's insight for the demo account and users active in the last 3 days."""
    import main  # lazy: main imports this module

    _state["runs"]["precompute_insights"] += 1
    day = _today()
    if (day, "all") in _state["insight_done"]:
        return 0
    since = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
    with SessionLocal() as db:
        ids = list(dict.fromkeys(
            ([main.demo_user_id] if main.demo_user_id else []) +
            list(db.scalars(select(DailyInsight.user_id).where(DailyInsight.day >= since).distinct().limit(limit)))))
    done = 0
    for uid in ids:
        if (day, uid) in _state["insight_done"]:
            continue
        await main.prewarm_insight(uid)
        done += 1
        with SessionLocal() as db:
            model = db.scalar(select(DailyInsight.model).where(DailyInsight.user_id == uid, DailyInsight.day == day))
        if model != main.dashboard.RULE_BASED_LABEL:  # no AI answer yet: try again in an hour
            _state["insight_done"].add((day, uid))
    _state["insight_done"] = {k for k in _state["insight_done"] if k[0] == day}  # forget older days
    if done == 0:
        _state["insight_done"].add((day, "all"))  # everyone known is done: no DB queries until tomorrow
    return done


# --- lifecycle ----------------------------------------------------------------------------
def enabled() -> bool:
    return os.getenv("SCHEDULER", "1") == "1"  # tests turn it off


def start() -> None:
    global _scheduler
    if not enabled() or _scheduler is not None:
        return
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    _scheduler = AsyncIOScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1,
                                                                "misfire_grace_time": 300})
    now = datetime.now(timezone.utc)
    _scheduler.add_job(anomaly_scan, "interval", minutes=15, id="anomaly_scan", next_run_time=now + timedelta(seconds=20))
    _scheduler.add_job(precompute_insights, "cron", minute=5, id="precompute_insights",
                       next_run_time=now + timedelta(seconds=45))
    _scheduler.start()
    logger.info("scheduler started: %s", [j.id for j in _scheduler.get_jobs()])


def stop() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def status() -> dict[str, Any]:
    jobs = [{"id": j.id, "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
            for j in (_scheduler.get_jobs() if _scheduler else [])]
    return {"running": _scheduler is not None, "jobs": jobs, "runs": _state["runs"],
            "last_anomaly_scan": _state["last_scan_at"], "last_error": _state["last_error"],
            "active_anomalies": len(_state["alerts"]),
            "ai_explanations_today": _state["explain_budget"][1], "ai_explanations_per_day": EXPLAIN_PER_DAY}
