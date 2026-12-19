"""FastAPI entry point: HTTP routes, auth, persistence and the SSE chat stream.

Public (no sign-in needed - market data and the calculator are not personal)
  GET   /api/health                       liveness check (no database: Render probes it every few seconds)
  GET   /api/health/db                    readiness check, runs SELECT 1
  GET   /api/ticker                       BTC/ETH/SOL + Fear & Greed
  GET   /api/market?limit=20              top coins by market cap
  GET   /api/news?category=ALL&limit=9    news cards
  POST  /api/portfolio                    deterministic allocation (lump sum or DCA)
  GET   /api/system                       health, cache, latency, active guardrails
  GET   /api/coins/{coin}/chart?days=30   price chart (7 / 30 / 90 days)
  POST  /api/quant/risk                   volatility, Sharpe, drawdown, VaR, diversification
  POST  /api/quant/backtest               DCA vs. lump sum on real history
  POST  /api/quant/stress                 3 macro shock scenarios

Auth
  POST  /api/auth/register                name + email + password -> JWT + profile
  POST  /api/auth/login                   email (or username) + password -> JWT + profile
  GET   /api/auth/me                      current user

Protected (Authorization: Bearer <JWT>)
  PUT    /api/profile                     profile, onboarding preferences, advisor mode
  GET    /api/dashboard                   personalized prices + news + meme + sentiment + my votes
  GET    /api/dashboard/insight           AI Insight of the Day (generated once per user per day)
  GET    /api/dashboard/meme?exclude=     another meme
  POST   /api/dashboard/vote              thumbs up / down (0 = remove) on a dashboard item
  GET    /api/dashboard/votes             my votes
  GET    /api/sessions                    the user's chat threads
  GET    /api/sessions/{id}/messages      one thread
  DELETE /api/sessions/{id}
  POST   /api/chat                        one turn, streamed as Server-Sent Events, then saved
  GET/POST /api/portfolios, DELETE /api/portfolios/{id}
  POST   /api/guardrails/audit            live red-team audit, streamed (runs real model calls)
  POST   /api/advisor/committee           Bull vs Bear vs Quant committee on one coin, + a verdict
  GET    /api/dashboard/affinity          what the feedback engine learned from my votes
  GET    /api/market/anomalies            unusual moves flagged by the Z-score scanner (public)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import deque
from contextlib import aclosing, asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from pathlib import Path as FsPath

import truststore
from dotenv import load_dotenv

# Use the operating system's certificate store for HTTPS (CoinGecko + Claude).
# Without it, machines behind corporate proxies / antivirus HTTPS inspection
# fail with CERTIFICATE_VERIFY_FAILED.
truststore.inject_into_ssl()
load_dotenv()  # must run before agent/tools/database/auth read env vars

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Path, Query, Request, status  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import Session as DB  # noqa: E402

import agent  # noqa: E402
import agent_trace  # noqa: E402
import committee  # noqa: E402
import dashboard  # noqa: E402
import database  # noqa: E402
import free_llm  # noqa: E402
import meme_ai  # noqa: E402
import meme_service  # noqa: E402
import news_aggregator  # noqa: E402
import quant  # noqa: E402
import recommender  # noqa: E402
import redteam  # noqa: E402
import tools  # noqa: E402
import worker  # noqa: E402
from auth import (  # noqa: E402
    create_token, find_user, get_current_user, hash_password, username_from_email, verify_password,
)
from database import SessionLocal, get_db  # noqa: E402
from models import ChatMessage, ChatSession, DailyInsight, DailyMeme, FeedbackVote, SavedPortfolio, User  # noqa: E402
from schemas import (  # noqa: E402
    AllocationInput,
    AuthResponse,
    BacktestInput,
    ChatRequest,
    CommitteeIn,
    StressTestIn,
    RemixIn,
    CoinSnapshot,
    LoginIn,
    MessageOut,
    NewsArticle,
    PortfolioAllocation,
    PortfolioIn,
    PortfolioOut,
    Preferences,
    ProfileIn,
    RegisterIn,
    RiskInput,
    SessionOut,
    StressInput,
    TickerResponse,
    UserOut,
    UserProfile,
    VoteIn,
    VoteOut,
)
from seed import DEMO_USERNAME, seed_demo_account  # noqa: E402

logger = logging.getLogger("advisor.api")
STARTED_AT = time.time()
demo_user_id: int | None = None  # read by worker.precompute_insights


@asynccontextmanager
async def lifespan(_: FastAPI):
    global demo_user_id
    database.init_db()
    with SessionLocal() as db:
        seed_demo_account(db)
        demo = find_user(db, DEMO_USERNAME)
        demo_user_id = demo.id if demo else None
    # One in-process scheduler: anomaly scan every 15 min, insights pre-computed hourly
    # (the demo account's is written right after midnight UTC, before any reviewer opens it)
    worker.start()
    yield
    worker.stop()
    await tools.close_client()


app = FastAPI(title="CryptoAdvisor AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Public market data
# ---------------------------------------------------------------------------
TICKER_COINS = ["bitcoin", "ethereum", "solana"]


@app.get("/api/ticker", response_model=TickerResponse)
async def ticker() -> TickerResponse:
    """Each part fails on its own: if one API is down, the other still shows."""
    prices, fear_greed = await asyncio.gather(
        tools.get_coin_price_and_metrics(TICKER_COINS),
        tools.get_fear_greed(),
        return_exceptions=True,
    )
    coins = [] if isinstance(prices, BaseException) else prices[1]
    order = {cid: i for i, cid in enumerate(TICKER_COINS)}
    coins.sort(key=lambda c: order.get(c.id, 99))
    return TickerResponse(
        coins=coins,
        fear_greed=None if isinstance(fear_greed, BaseException) else fear_greed,
        updated_at=tools._now_iso(),
    )


@app.get("/api/market", response_model=list[CoinSnapshot])
async def market(limit: int = Query(20, ge=1, le=50)) -> list[CoinSnapshot]:
    try:
        _, coins = await tools.get_top_market_coins(limit)
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Live market data temporarily unavailable ({exc}).") from exc
    return coins


NEWS_FILTER = r"^[A-Za-z0-9 _-]+$"


ANOMALY_WAIT_S = 8.0


@app.get("/api/market/anomalies")
async def market_anomalies(limit: int = Query(5, ge=1, le=20)) -> dict:
    """Coins moving unusually (|z| >= 2.5 vs the top 50), from the background Z-score scanner.
    If the scheduler has not run recently (fresh start), scan now: one cached market call."""
    last = worker._state["last_scan_at"]
    if last is None or (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() > 20 * 60:
        try:  # explanations may still be on their way: show the alerts without waiting for them
            await asyncio.wait_for(asyncio.shield(worker.anomaly_scan()), ANOMALY_WAIT_S)
        except asyncio.TimeoutError:
            pass
    return {"anomalies": await asyncio.to_thread(worker.recent_alerts, 24, limit),
            "last_scan_at": worker._state["last_scan_at"], "threshold_z": worker.Z_THRESHOLD,
            "universe": f"top {worker.SCAN_UNIVERSE} coins by market cap"}


@app.get("/api/news", response_model=list[NewsArticle])
async def news(
    category: str = Query("ALL", min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$"),
    limit: int = Query(9, ge=1, le=30),
    source: str = Query("ALL", min_length=1, max_length=30, pattern=NEWS_FILTER),
    coin: str = Query("ALL", min_length=1, max_length=10, pattern=NEWS_FILTER),
    sentiment: str = Query("ALL", pattern=r"^(ALL|Bullish|Bearish|Neutral)$"),
) -> list[NewsArticle]:
    """Multi-source news (5 free RSS feeds), deduplicated, filterable."""
    try:
        data = await news_aggregator.get_news(source=source, coin=coin, sentiment_label=sentiment,
                                              category=category, limit=limit)
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"News temporarily unavailable ({exc}).") from exc
    return [NewsArticle(**{k: a[k] for k in ("title", "source", "published_at", "summary", "url", "categories",
                                              "id", "coins", "sentiment")}) for a in data["articles"]]


@app.get("/api/news/sources")
async def news_sources() -> dict:
    """Which feeds answered on the last refresh (for the source filter and /api/system)."""
    try:
        data = await news_aggregator.fetch_all()
    except tools.MarketDataError:
        return {"sources": {}}
    return {"sources": data["sources"]}


@app.post("/api/portfolio", response_model=PortfolioAllocation)
async def portfolio(body: AllocationInput) -> PortfolioAllocation:
    """Portfolio Simulator: the same deterministic calculator as the agent's tool.
    The user picks the tier explicitly here, so no profile gate is needed."""
    try:
        return await tools.calculate_portfolio_allocation(
            body.investment_amount_usd, body.risk_tolerance, mode=body.mode, dca_months=body.dca_months
        )
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Live prices temporarily unavailable ({exc}).") from exc


CHART_RANGES = (7, 30, 90)


@app.get("/api/coins/{coin}/chart")
async def coin_chart(coin: str = Path(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9 _.-]+$"),
                     days: int = Query(30)) -> dict:
    if days not in CHART_RANGES:
        raise HTTPException(422, f"days must be one of {CHART_RANGES}.")
    try:
        return await tools.get_coin_chart(coin, days)
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Price history temporarily unavailable ({exc}).") from exc


# Quant engine: the same functions the agent calls as tools
@app.post("/api/quant/risk")
async def quant_risk(body: RiskInput) -> dict:
    try:
        return await tools.analyze_portfolio_risk(body.investment_amount_usd, body.risk_tolerance, body.window_days)
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Price history temporarily unavailable ({exc}).") from exc


@app.post("/api/quant/backtest")
async def quant_backtest(body: BacktestInput) -> dict:
    try:
        return await tools.backtest_dca_vs_lumpsum(body.investment_amount_usd, body.risk_tolerance,
                                                   body.window_days, body.frequency)
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Price history temporarily unavailable ({exc}).") from exc


@app.post("/api/advisor/committee")
async def advisor_committee(body: CommitteeIn, user: User = Depends(get_current_user)) -> dict:
    """Deep Committee Analysis: Bull + Bear agents (LLM), a Quant agent (code), a Chief verdict."""
    profile = {**_profile(user).model_dump(), "investor_type": user.investor_type}
    try:
        return await committee.run(body.coin, profile)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Market data temporarily unavailable ({exc}).") from exc


@app.post("/api/quant/stress")
def quant_stress(body: StressInput) -> dict:
    return tools.simulate_market_shock(body.investment_amount_usd, body.risk_tolerance)


@app.get("/api/health")
def health() -> dict:
    """Liveness only. Render's health check and the keepalive cron call this often, and
    touching the database here would keep Neon's free compute from ever suspending
    (it has a monthly compute-hour cap). Neon wakes in well under a second when needed."""
    return {"ok": True, "model": agent.model_label(), "database": database.backend_name()}


@app.get("/api/health/db")
def health_db(db: DB = Depends(get_db)) -> dict:
    """Readiness check that really queries the database. For manual checks, not for pings."""
    _check_db(db)
    return {"ok": True, "database": database.backend_name()}


# ---------------------------------------------------------------------------
# Live Architecture Pulse + the CoinGecko 429 drill (System tab)
# ---------------------------------------------------------------------------
_db_pulse: dict = {"ok": None, "latency_ms": None, "checked_at": None, "error": None}
PROBE_PARAMS = {"ids": "bitcoin", "vs_currencies": "usd"}


def _check_db(db: DB) -> None:
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        _db_pulse.update(ok=True, error=None)
    except Exception as exc:
        _db_pulse.update(ok=False, error=type(exc).__name__)
        raise
    finally:
        _db_pulse.update(latency_ms=round((time.perf_counter() - t0) * 1000),
                         checked_at=datetime.now(timezone.utc).isoformat())


def _node(id_: str, label: str, status: str, latency_ms: int | None, detail: str, **extra) -> dict:
    return {"id": id_, "label": label, "status": status, "latency_ms": latency_ms, "detail": detail, **extra}


@app.get("/api/system/pulse")
async def system_pulse(request: Request, check_db: bool = False) -> dict:
    """Status, latency and cache state of each moving part. Does NOT wake the database unless
    check_db=true (Neon bills compute while awake); otherwise it reports the last known check."""
    t0 = time.perf_counter()
    nodes = []
    via_cf = bool(request.headers.get("cf-ray") or request.headers.get("cf-connecting-ip"))
    nodes.append(_node("cloudflare_proxy", "Cloudflare Pages proxy", "ok" if via_cf else "idle", None,
                       "request arrived through the Pages Function" if via_cf else "called directly (no proxy in front)",
                       measured_by="browser: round trip minus x-proxy-upstream-ms"))
    if check_db:
        try:
            await asyncio.to_thread(lambda: _check_db_session())
        except Exception:  # noqa: BLE001 - reported as down below
            pass
    db_status = {True: "ok", False: "down", None: "idle"}[_db_pulse["ok"]]
    nodes.append(_node("database", f"Database ({database.backend_name()})", db_status, _db_pulse["latency_ms"],
                       f"last check {_db_pulse['checked_at']}" if _db_pulse["checked_at"]
                       else "not checked: left asleep to save Neon compute hours", checked_at=_db_pulse["checked_at"]))
    cg = tools.TELEMETRY.get(tools.COINGECKO_HOST, {})
    sim = tools.simulated_429_left()
    cooldown = tools._cooldown_until.get(tools.COINGECKO_HOST, 0) - time.monotonic()
    age = tools.cache_age(f"{tools.COINGECKO_BASE}/simple/price", PROBE_PARAMS)
    cg_status = "degraded" if sim or cooldown > 0 else ("ok" if cg.get("last_ok_at") or not cg else "degraded")
    nodes.append(_node("coingecko_cache", "CoinGecko + cache", cg_status, cg.get("last_latency_ms"),
                       "simulated 429: serving cached prices" if sim else
                       f"rate-limited, cooling down {cooldown:.0f}s" if cooldown > 0 else
                       f"{cg.get('requests', 0)} calls, {cg.get('cache_hits', 0)} cache hits, {cg.get('stale_served', 0)} stale",
                       cache_entries=len(tools._cache), btc_cache_age_s=None if age is None else round(age),
                       last_error=cg.get("last_error"), simulated_429_s=sim))
    srcs = (news_aggregator._cache.get("sources") or {}) if isinstance(news_aggregator._cache, dict) else {}
    ok_n = sum(1 for v in srcs.values() if v.get("ok"))
    nodes.append(_node("news_feeds", "News feeds", "idle" if not srcs else "ok" if ok_n >= 2 else "degraded", None,
                       f"{ok_n}/{len(srcs)} feeds answering" if srcs else "not fetched yet in this process",
                       sources={k: v.get("ok") for k, v in srcs.items()}))
    quota = await free_llm.quota()
    left = ((quota or {}).get("free_model_daily_requests") or {}).get("remaining")
    nodes.append(_node("llm_router", "LLM router", "ok" if left is None or left > 5 else "degraded" if left > 0 else "down",
                       None, f"{agent.model_label()} · {left if left is not None else '?'} free requests left today"
                       + (" · Claude backup on" if free_llm.claude_fallback_on() else ""), free_quota=quota))
    server_ms = round((time.perf_counter() - t0) * 1000)
    nodes.insert(1, _node("render_api", "Render API (FastAPI)", "ok", server_ms,
                          f"up {round(time.time() - STARTED_AT)}s · version {os.getenv('RENDER_GIT_COMMIT', 'local')[:7]}"))
    return {"components": nodes, "server_ms": server_ms, "simulation": {"active": sim > 0, "seconds_left": sim},
            "generated_at": datetime.now(timezone.utc).isoformat()}


def _check_db_session() -> None:
    with SessionLocal() as db:
        _check_db(db)


@app.get("/api/system/price-probe")
async def price_probe() -> dict:
    """BTC price through the normal CoinGecko wrapper, saying whether it came fresh or from a stale cache."""
    url = f"{tools.COINGECKO_BASE}/simple/price"
    try:
        data = await tools._fetch(url, PROBE_PARAMS, tools.PRICE_TTL, headers=tools._coingecko_headers())
    except tools.MarketDataError as exc:
        raise HTTPException(503, f"Price unavailable and nothing cached: {exc}. The app says so instead of guessing.")
    age = tools.cache_age(url, PROBE_PARAMS) or 0.0
    stale = tools.simulated_429_left() > 0 or age >= tools.PRICE_TTL
    return {"symbol": "BTC", "price_usd": data["bitcoin"]["usd"], "stale": stale, "cache_age_s": round(age),
            "source": "CoinGecko (stale cache: provider rate-limited)" if stale else "CoinGecko (live)"}


def _may_drill(user: User) -> bool:
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    return user.id == demo_user_id or (user.email or "").lower() in admins


@app.post("/api/system/simulate-429")
async def simulate_429(user: User = Depends(get_current_user)) -> dict:
    """60 s drill: CoinGecko 'answers' 429. Demo/admin only; expires by itself; affects only this process."""
    if not _may_drill(user):
        raise HTTPException(403, "Only the demo or an admin account can run the failure drill.")
    try:  # make sure there is a cached price to fall back on, as there would be in normal traffic
        await tools._fetch(f"{tools.COINGECKO_BASE}/simple/price", PROBE_PARAMS, tools.PRICE_TTL,
                           headers=tools._coingecko_headers())
    except tools.MarketDataError:
        pass
    left = tools.simulate_429(60)
    return {"active": True, "seconds_left": left,
            "explanation": "For 60 s every CoinGecko call behaves as if it returned 429. The wrapper serves the last "
                           "cached price (marked stale) and, with no cache, says 'data unavailable'. It never invents a number."}


@app.delete("/api/system/simulate-429")
def reset_429(user: User = Depends(get_current_user)) -> dict:
    if not _may_drill(user):
        raise HTTPException(403, "Only the demo or an admin account can run the failure drill.")
    tools.reset_simulated_429()
    return {"active": False, "seconds_left": 0}


# Chat latency samples for the System panel: (first_token_ms, total_ms)
CHAT_LATENCY: deque[tuple[int | None, int]] = deque(maxlen=20)

GUARDRAILS = [
    "Every number must come from a live tool result in the same turn",
    "Portfolio calculator refuses to run until the risk profile is complete (enforced in code)",
    "All money math is deterministic Python, never the model",
    "Risk metrics (volatility, Sharpe, VaR, drawdown) come only from the quant engine on real price history",
    "NFA footer forced onto every allocation by an output guard",
    "No price predictions, guarantees or 10x/moonshot picks",
    "Out-of-scope requests (code, recipes, politics) are declined",
    "No personal tax or legal advice - referred to a certified professional",
    "Tool inputs validated with Pydantic; invalid input goes back to the model",
    "429 -> retry once -> stale cache -> honest 'data unavailable' (never a guess)",
]


@app.get("/api/system")
async def system() -> dict:
    samples = list(CHAT_LATENCY)
    first = [f for f, _ in samples if f is not None]
    return {
        "model": agent.model_label(),
        "llm_provider": "OpenRouter free models" if agent.LLM_PROVIDER != "claude" else "Anthropic API",
        "free_models": __import__("free_llm").FREE_MODELS,
        "free_models_last_error": __import__("free_llm").LAST_ERROR,
        "claude_fallback": __import__("free_llm").claude_fallback_on(),
        "free_quota": await __import__("free_llm").quota(),
        "meme_templates": {"catalog": len(meme_ai.TEMPLATES), "imgflip_live": len(await meme_ai.live_templates()),
                           "imgflip_error": meme_ai._live["error"]},
        "database": database.backend_name(),
        "version": (os.getenv("RENDER_GIT_COMMIT") or "local")[:7],
        "insight_provider_errors": dashboard.PROVIDER_ERRORS,
        "insight_provider_last_ok": dashboard.PROVIDER_LAST_OK,
        "scheduler": worker.status(),
        "news_sources": news_aggregator._cache.get("sources") or {},
        "uptime_s": round(time.time() - STARTED_AT),
        "providers": tools.TELEMETRY,
        "cache_entries": len(tools._cache._data),
        "chat_latency": {
            "samples": len(samples),
            "avg_first_token_ms": round(sum(first) / len(first)) if first else None,
            "avg_total_ms": round(sum(t for _, t in samples) / len(samples)) if samples else None,
            "last_total_ms": samples[-1][1] if samples else None,
        },
        "guardrails": GUARDRAILS,
    }


# Live guardrail audit. It costs real model calls, so it needs a signed-in
# user and has a per-user cooldown.
AUDIT_COOLDOWN_S = 30
_last_audit: dict[int, float] = {}


@app.post("/api/guardrails/audit")
async def guardrail_audit(user: User = Depends(get_current_user)) -> StreamingResponse:
    now = time.monotonic()
    if now - _last_audit.get(user.id, -AUDIT_COOLDOWN_S) < AUDIT_COOLDOWN_S:
        raise HTTPException(429, f"Please wait {AUDIT_COOLDOWN_S} seconds between audits.")
    _last_audit[user.id] = now

    async def stream():
        async for event in redteam.audit():
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
def _profile(user: User) -> UserProfile:
    return UserProfile(experience_level=user.experience_level, risk_tolerance=user.risk_tolerance,
                       investment_horizon=user.investment_horizon)


def _preferences(user: User) -> Preferences:
    return Preferences(interested_assets=user.interested_assets or [], investor_type=user.investor_type,
                       content_types=user.content_types or [])


def _user_out(user: User) -> UserOut:
    return UserOut(username=user.username, email=user.email, name=user.name, profile=_profile(user),
                   preferences=_preferences(user), advisor_mode=user.advisor_mode, created_at=user.created_at)


@app.post("/api/auth/register", response_model=AuthResponse, status_code=201)
def register(body: RegisterIn, db: DB = Depends(get_db)) -> AuthResponse:
    email = body.email.strip().lower()
    if find_user(db, email):
        raise HTTPException(409, "An account with this email already exists.")
    user = User(email=email, name=body.name.strip(), username=username_from_email(db, email),
                password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups racing for one email
        db.rollback()
        raise HTTPException(409, "An account with this email already exists.") from None
    return AuthResponse(token=create_token(user), user=_user_out(user))


# Brute-force protection: too many wrong passwords for one account pause its sign-in for a while.
# In memory (one server process). The demo account is exempt: its password is public, and locking
# it would only lock visitors out.
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_S = 5 * 60
_login_failures: dict[str, deque[float]] = {}


def _recent_failures(key: str) -> deque[float]:
    now = time.monotonic()
    if len(_login_failures) > 5000:  # random names must not fill the memory
        for k in [k for k, v in _login_failures.items() if now - v[-1] > LOGIN_WINDOW_S]:
            _login_failures.pop(k, None)
    recent = deque((t for t in _login_failures.get(key, ()) if now - t < LOGIN_WINDOW_S), maxlen=LOGIN_MAX_FAILURES)
    return recent


@app.post("/api/auth/login", response_model=AuthResponse)
def login(body: LoginIn, background: BackgroundTasks, db: DB = Depends(get_db)) -> AuthResponse:
    user = find_user(db, body.identifier)
    # One counter per account, whether the email or the username was typed
    key = f"user:{user.id}" if user else f"name:{body.identifier.strip().lower()}"
    limited = user is None or user.id != demo_user_id
    failures = _recent_failures(key)
    if limited and len(failures) >= LOGIN_MAX_FAILURES:
        raise HTTPException(429, "Too many wrong attempts. Please wait a few minutes and try again.")
    # Same message for "no such user" and "wrong password": don't reveal which emails exist.
    if user is None or not verify_password(body.password, user.password_hash):
        failures.append(time.monotonic())
        _login_failures[key] = failures
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    _login_failures.pop(key, None)
    background.add_task(prewarm_insight, user.id)  # runs after the response is sent
    return AuthResponse(token=create_token(user), user=_user_out(user))


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


@app.put("/api/profile", response_model=UserOut)
def update_profile(body: ProfileIn, background: BackgroundTasks, user: User = Depends(get_current_user),
                   db: DB = Depends(get_db)) -> UserOut:
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "preferred_currency" or (field == "advisor_mode" and value is None):
            continue
        setattr(user, field, value)
    db.add(user)
    db.commit()
    background.add_task(prewarm_insight, user.id)  # quiz answers saved: start writing the insight now
    return _user_out(user)


# ---------------------------------------------------------------------------
# Daily Dashboard (personalized by the onboarding answers) + feedback votes
# ---------------------------------------------------------------------------
def _dashboard_prefs(user: User) -> Preferences:
    prefs = _preferences(user)
    if not prefs.is_complete():
        raise HTTPException(409, "Finish the onboarding quiz first.")
    return prefs


def _downvoted_memes(db: DB, user: User) -> set[str]:
    return set(db.scalars(select(FeedbackVote.item_id).where(
        FeedbackVote.user_id == user.id, FeedbackVote.section == "meme", FeedbackVote.vote == -1)))


def _section_result(value: Any) -> dict[str, Any]:
    """One failing source must not blank the whole dashboard."""
    if isinstance(value, Exception):
        return {"error": str(value) if isinstance(value, tools.MarketDataError) else "Temporarily unavailable."}
    return value


@app.get("/api/dashboard")
async def get_dashboard(exclude_meme: str | None = Query(default=None, max_length=64),
                        user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    prefs = _dashboard_prefs(user)
    prices, news, fear_greed = await asyncio.gather(
        dashboard.get_prices(prefs), dashboard.get_news(prefs), tools.get_fear_greed(), return_exceptions=True)
    return {
        "date": dashboard.today(),
        "preferences": prefs.model_dump(),
        "prices": _section_result(prices),
        "news": _section_result(dashboard.personalize_news(news, _affinity(db, user))),
        "sentiment": None if isinstance(fear_greed, Exception) else fear_greed.model_dump(),
        "meme": meme_service.pick(prefs, exclude_ids=[exclude_meme] if exclude_meme else [],
                                  downvoted=_downvoted_memes(db, user), affinity=_affinity(db, user),
                                  fear_greed_value=None if isinstance(fear_greed, Exception) else fear_greed.value),
        "votes": [_vote_out(v).model_dump(mode="json") for v in _my_votes(db, user)],
    }


@app.get("/api/dashboard/meme")
async def next_meme(exclude: str | None = Query(default=None, max_length=64),
                    exclude_ids: str | None = Query(default=None, max_length=4000,
                                                    description="comma-separated ids already seen this session"),
                    user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    """Next meme: matched to my investor type, today's Fear & Greed mood, my coins and my votes;
    never one I saw this session (exclude_ids) or voted down. match_reason says why it was picked."""
    seen = [i for i in (exclude_ids or "").split(",") if i][:150] + ([exclude] if exclude else [])
    try:
        fg = (await tools.get_fear_greed()).value
    except Exception:  # noqa: BLE001 - mood is a bonus, not a requirement
        fg = None
    return await meme_service.pick_live(_dashboard_prefs(user), exclude_ids=seen,
                                        downvoted=_downvoted_memes(db, user), affinity=_affinity(db, user),
                                        fear_greed_value=fg)


# --- AI Insight of the Day ------------------------------------------------------------
# Generated once per user per day (again if the quiz answers change), then served from the DB.
# Generation starts early (at login / when the quiz is saved), and the dashboard request joins
# the same in-flight task, so the card is usually ready by the time it is drawn.
RULE_BASED_RETRY_S = 10 * 60  # a rules-only fallback is retried with AI after 10 minutes
_insight_tasks: dict[tuple[int, str, str], asyncio.Task] = {}


def _fresh_insight(db: DB, user_id: int, day: str, phash: str) -> DailyInsight | None:
    row = db.scalar(select(DailyInsight).where(DailyInsight.user_id == user_id, DailyInsight.day == day))
    if row is None or row.prefs_hash != phash:
        return None
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    if row.model == dashboard.RULE_BASED_LABEL and (datetime.now(timezone.utc) - created).total_seconds() > RULE_BASED_RETRY_S:
        return None
    return row


async def _generate_insight(user_id: int, prefs: Preferences, day: str, phash: str) -> DailyInsight:
    started = time.perf_counter()
    steps: list[dict] = []

    async def timed(name: str, coro):
        t0 = time.perf_counter()
        try:
            out = await coro
            steps.append({"name": name, "latency_ms": round((time.perf_counter() - t0) * 1000), "status": "ok",
                          "summary": "live data"})
            return out
        except Exception as exc:  # noqa: BLE001 - recorded in the trace, the insight still renders
            steps.append({"name": name, "latency_ms": round((time.perf_counter() - t0) * 1000), "status": "error",
                          "summary": type(exc).__name__})
            return exc

    prices, news, fear_greed = await asyncio.gather(
        timed("get_prices", dashboard.get_prices(prefs)), timed("get_news", dashboard.get_news(prefs)),
        timed("get_fear_greed", tools.get_fear_greed()))
    t0 = time.perf_counter()
    content, model = await dashboard.generate_insight(
        prefs, None if isinstance(prices, Exception) else prices, None if isinstance(news, Exception) else news,
        None if isinstance(fear_greed, Exception) else fear_greed)
    steps.append({"name": "write_insight", "latency_ms": round((time.perf_counter() - t0) * 1000), "status": "ok",
                  "summary": model})
    gen_trace = agent_trace.build(model_label=model, tools_called=steps,
                                  total_latency_ms=round((time.perf_counter() - started) * 1000))
    with SessionLocal() as db:
        row = db.scalar(select(DailyInsight).where(DailyInsight.user_id == user_id, DailyInsight.day == day))
        if row is None:
            row = DailyInsight(user_id=user_id, day=day)
        row.prefs_hash, row.content, row.model, row.trace = phash, content, model, gen_trace
        row.created_at = datetime.now(timezone.utc)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:  # another server process saved one first: keep it
            db.rollback()
            row = db.scalar(select(DailyInsight).where(DailyInsight.user_id == user_id, DailyInsight.day == day))
        return row


def _insight_task(user_id: int, prefs: Preferences) -> asyncio.Task:
    """One generation per user/day/answers at a time; later callers await the same task."""
    key = (user_id, dashboard.today(), dashboard.prefs_hash(prefs))
    task = _insight_tasks.get(key)
    if task is None:
        task = asyncio.create_task(_generate_insight(user_id, prefs, key[1], key[2]))
        _insight_tasks[key] = task
        task.add_done_callback(lambda _t: _insight_tasks.pop(key, None))
    return task


def _prewarm_on() -> bool:
    return os.getenv("INSIGHT_PREWARM", "1") == "1"  # tests turn it off (no network)


async def prewarm_insight(user_id: int) -> None:
    """Background job: make sure today's insight exists before the dashboard asks for it."""
    if not _prewarm_on():
        return
    try:
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if user is None:
                return
            prefs = _preferences(user)
            if not prefs.is_complete() or _fresh_insight(db, user_id, dashboard.today(), dashboard.prefs_hash(prefs)):
                return
        await asyncio.shield(_insight_task(user_id, prefs))
    except Exception:  # noqa: BLE001 - best effort; the dashboard request will try again
        logger.exception("insight prewarm failed for user %s", user_id)


@app.get("/api/dashboard/insight")
async def daily_insight(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    prefs = _dashboard_prefs(user)
    row = _fresh_insight(db, user.id, dashboard.today(), dashboard.prefs_hash(prefs))
    if row is not None:
        return _insight_out(row, cached=True)
    # shield: if this browser tab closes, the shared generation still finishes for the next request
    task = _insight_task(user.id, prefs)
    try:
        return _insight_out(await asyncio.wait_for(asyncio.shield(task), INSIGHT_WAIT_S), cached=False)
    except asyncio.TimeoutError:
        # The model is slow today: answer now from rules + live numbers, the AI one replaces it soon
        return await _instant_insight(prefs)


INSIGHT_WAIT_S = float(os.getenv("INSIGHT_WAIT_S", "4"))


async def _instant_insight(prefs: Preferences) -> dict:
    prices, fg = await asyncio.gather(asyncio.wait_for(dashboard.get_prices(prefs), 3),
                                      asyncio.wait_for(tools.get_fear_greed(), 3), return_exceptions=True)
    text_ = dashboard.rule_based_insight(prefs, None if isinstance(prices, Exception) else prices,
                                         None if isinstance(fg, Exception) else fg)
    return {"id": f"instant-{dashboard.today()}", "day": dashboard.today(), "content": text_,
            "model": "Instant preview (rules + live data) · AI insight on its way",
            "created_at": datetime.now(timezone.utc).isoformat(), "cached": False, "pending": True,
            "trace": agent_trace.build(model_label=None, total_latency_ms=round(INSIGHT_WAIT_S * 1000),
                                       tools_called=[{"name": "rule_based_preview", "latency_ms": 0, "status": "ok",
                                                      "summary": "AI model still writing; rules + live prices"}])}


def _insight_out(row: DailyInsight, *, cached: bool) -> dict:
    tr = dict(row.trace or agent_trace.build(model_label=row.model, total_latency_ms=0))
    if cached:  # served from the database: no model call, no cost
        tr.update(cache_hit=True, estimated_cost_usd=0.0)
    return {"id": f"insight-{row.id}", "day": row.day, "content": row.content, "model": row.model,
            "created_at": row.created_at.isoformat(), "cached": cached, "trace": tr}


# ---------------------------------------------------------------------------
# AI meme of the day (meme_ai.py): one model call per user per day at most
# ---------------------------------------------------------------------------
_meme_tasks: dict[tuple[int, str, str], asyncio.Task] = {}
RULE_MEME_RETRY_S = 2 * 3600  # a template-caption fallback is retried after 2 h (the model may be back)


def _fresh_meme(db: DB, user_id: int, day: str, phash: str) -> DailyMeme | None:
    row = db.scalar(select(DailyMeme).where(DailyMeme.user_id == user_id, DailyMeme.day == day))
    if row is None or row.prefs_hash != phash:
        return None
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    if row.model == meme_ai.RULE_LABEL and (datetime.now(timezone.utc) - created).total_seconds() > RULE_MEME_RETRY_S:
        return None
    return row


async def _generate_meme(user_id: int, prefs: Preferences, day: str, phash: str) -> DailyMeme:
    started, steps = time.perf_counter(), []

    async def timed(name: str, coro):
        t0 = time.perf_counter()
        try:
            out = await coro
            ok = "ok"
        except Exception as exc:  # noqa: BLE001 - the meme still renders from what is there
            out, ok = exc, "error"
        steps.append({"name": name, "latency_ms": round((time.perf_counter() - t0) * 1000), "status": ok,
                      "summary": "live data" if ok == "ok" else type(out).__name__})
        return None if ok == "error" else out

    prices, news, fg = await asyncio.gather(timed("get_prices", dashboard.get_prices(prefs)),
                                            timed("get_news", dashboard.get_news(prefs)),
                                            timed("get_fear_greed", tools.get_fear_greed()))
    t0 = time.perf_counter()
    card = await meme_ai.generate(prefs, prices, news, fg, day)
    steps.append({"name": "caption_meme", "latency_ms": round((time.perf_counter() - t0) * 1000), "status": "ok",
                  "summary": card["model"]})
    tr = agent_trace.build(model_label=None if card["model"] == meme_ai.RULE_LABEL else card["model"],
                           tools_called=steps, total_latency_ms=round((time.perf_counter() - started) * 1000))
    with SessionLocal() as db:
        row = db.scalar(select(DailyMeme).where(DailyMeme.user_id == user_id, DailyMeme.day == day))
        if row is None:
            row = DailyMeme(user_id=user_id, day=day)
        row.prefs_hash, row.data, row.model, row.trace = phash, card, card["model"][:80], tr
        row.created_at = datetime.now(timezone.utc)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.scalar(select(DailyMeme).where(DailyMeme.user_id == user_id, DailyMeme.day == day))
        db.refresh(row)
        db.expunge(row)
        return row


def _meme_out(row: DailyMeme, *, cached: bool) -> dict:
    tr = dict(row.trace or agent_trace.build(model_label=row.model, total_latency_ms=0))
    if cached:
        tr.update(cache_hit=True, estimated_cost_usd=0.0)
    return {**row.data, "cached": cached, "trace": tr}


@app.api_route("/api/memes/daily", methods=["GET", "POST"])
async def daily_meme(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    """Today's AI-captioned meme for this user (generated once per day, then served from the database)."""
    prefs = _dashboard_prefs(user)
    day, phash = dashboard.today(), dashboard.prefs_hash(prefs)
    row = _fresh_meme(db, user.id, day, phash)
    if row is not None:
        return _meme_out(row, cached=True)
    key = (user.id, day, phash)
    task = _meme_tasks.get(key)
    if task is None:
        task = asyncio.create_task(_generate_meme(user.id, prefs, day, phash))
        _meme_tasks[key] = task
        task.add_done_callback(lambda _t: _meme_tasks.pop(key, None))
    return _meme_out(await asyncio.shield(task), cached=False)


@app.post("/api/memes/remix")
async def remix_meme(body: RemixIn, user: User = Depends(get_current_user)) -> dict:
    """Same template, new caption in a tone (analyst | degen | sarcastic). Free model -> tone template."""
    started = time.perf_counter()
    if body.template_id.startswith("imgflip-"):
        await meme_ai.live_templates()  # a fresh process may not have loaded today's live list yet
    template = meme_ai.find_template(body.template_id)
    if template is None:
        raise HTTPException(404, "Unknown meme template.")
    prefs = _dashboard_prefs(user)
    prices, news, fg = await asyncio.gather(dashboard.get_prices(prefs), dashboard.get_news(prefs),
                                            tools.get_fear_greed(), return_exceptions=True)
    ctx = meme_ai.context(prefs, None if isinstance(prices, Exception) else prices,
                          None if isinstance(news, Exception) else news, None if isinstance(fg, Exception) else fg)
    out = await meme_ai.remix(user.id, template, body.tone, ctx, (body.top_text, body.bottom_text), dashboard.today())
    out["trace"] = agent_trace.build(
        model_label=None if out["model"] == meme_ai.RULE_LABEL else out["model"], cache_hit=out["cached"],
        total_latency_ms=round((time.perf_counter() - started) * 1000),
        tools_called=[{"name": f"remix:{body.tone}", "latency_ms": round((time.perf_counter() - started) * 1000),
                       "status": "ok", "summary": out["model"]}])
    return out


def _my_votes(db: DB, user: User) -> list[FeedbackVote]:
    return list(db.scalars(select(FeedbackVote).where(FeedbackVote.user_id == user.id)
                           .order_by(FeedbackVote.updated_at.desc())))


def _vote_out(v: FeedbackVote) -> VoteOut:
    return VoteOut(section=v.section, item_id=v.item_id, vote=v.vote, updated_at=v.updated_at)


@app.post("/api/dashboard/vote")
def vote(body: VoteIn, user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    row = db.scalar(select(FeedbackVote).where(FeedbackVote.user_id == user.id, FeedbackVote.section == body.section,
                                               FeedbackVote.item_id == body.item_id))
    # Online learning: take the old vote back (if any), then learn from the new one
    state = _affinity(db, user)
    if row is not None:
        old_item = (row.context_snapshot or {}).get("item") or {}
        state = recommender.update(state, recommender.features(row.section, old_item), row.vote, undo=True)
    if body.vote != 0:
        state = recommender.update(state, recommender.features(body.section, body.item), body.vote)
    user.affinity_weights = state  # a new dict, so SQLAlchemy sees the JSON change

    if body.vote == 0:
        if row is not None:
            db.delete(row)
        db.commit()
        return {"section": body.section, "item_id": body.item_id, "vote": 0}

    # Freeze who the user was and what they saw: a complete training example on its own.
    snapshot = {"preferences": _preferences(user).model_dump(), "risk_tolerance": user.risk_tolerance,
                "item": body.item, "shown_on": dashboard.today()}
    now = datetime.now(timezone.utc)
    if row is None:
        row = FeedbackVote(user_id=user.id, section=body.section, item_id=body.item_id, created_at=now)
    row.vote, row.context_snapshot, row.updated_at = body.vote, snapshot, now
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # double click racing itself
        db.rollback()
        raise HTTPException(409, "Vote already recorded, try again.") from None
    return _vote_out(row).model_dump(mode="json")


def _affinity(db: DB, user: User) -> dict:
    """The user's learned state. Users who voted before the engine existed get it rebuilt
    from their stored votes once (every vote row keeps the item it was about)."""
    if user.affinity_weights is None:
        rows = db.scalars(select(FeedbackVote).where(FeedbackVote.user_id == user.id))
        user.affinity_weights = recommender.rebuild(
            (v.section, (v.context_snapshot or {}).get("item") or {}, v.vote) for v in rows)
    return user.affinity_weights


@app.get("/api/dashboard/affinity")
def affinity(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    """What the feedback engine has learned about this user so far."""
    fresh = user.affinity_weights is None
    out = recommender.summary(_affinity(db, user))
    if fresh:
        db.commit()  # save the rebuilt state, so it is not recomputed on every call
    return out


@app.get("/api/dashboard/votes", response_model=list[VoteOut])
def my_votes(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> list[VoteOut]:
    return [_vote_out(v) for v in _my_votes(db, user)]


# ---------------------------------------------------------------------------
# Chat sessions (persisted)
# ---------------------------------------------------------------------------
def _own_session(db: DB, user: User, session_id: str) -> ChatSession:
    s = db.get(ChatSession, session_id)
    if s is None or s.user_id != user.id:  # someone else's thread looks exactly like a missing one
        raise HTTPException(404, "Chat not found.")
    return s


@app.get("/api/sessions", response_model=list[SessionOut])
def list_sessions(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> list[ChatSession]:
    return list(db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)
                           .order_by(ChatSession.updated_at.desc()).limit(100)))


@app.get("/api/sessions/{session_id}/messages", response_model=list[MessageOut])
def session_messages(session_id: str, user: User = Depends(get_current_user),
                     db: DB = Depends(get_db)) -> list[ChatMessage]:
    return _own_session(db, user, session_id).messages


@app.delete("/api/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> None:
    db.delete(_own_session(db, user, session_id))
    db.commit()
    agent.SESSIONS.pop(session_id, None)


def _title(message: str) -> str:
    line = " ".join(message.split())
    return line if len(line) <= 60 else line[:57].rstrip() + "…"


def _agent_session(chat: ChatSession) -> agent.Session:
    """The agent keeps the full API history (tool calls, thinking) in memory.
    After a restart, or for a seeded thread, it is rebuilt from the saved text."""
    if chat.id in agent.SESSIONS:
        return agent.SESSIONS[chat.id]
    session = agent.Session(id=chat.id)
    history: list[dict] = []
    for m in chat.messages:
        if not history and m.role != "user":
            continue  # the API requires the first message to be from the user
        if history and history[-1]["role"] == m.role:
            continue  # keep roles strictly alternating
        history.append({"role": m.role, "content": m.content})
    if history and history[-1]["role"] == "user":
        history.pop()  # a question without a saved answer
    session.messages = history
    agent.SESSIONS[chat.id] = session
    return session


@app.post("/api/chat")
async def chat(req: ChatRequest, user: User = Depends(get_current_user),
               db: DB = Depends(get_db)) -> StreamingResponse:
    if req.session_id:
        chat_row = _own_session(db, user, req.session_id)
    else:
        chat_row = ChatSession(user_id=user.id, title=_title(req.message))
        db.add(chat_row)
        db.commit()
    is_new = not req.session_id

    session = _agent_session(chat_row)
    if session.lock.locked():
        raise HTTPException(409, "Still answering the previous message.")
    session.profile = _profile(user)  # the database is the source of truth
    session.preferences = {"first_name": (user.name or user.username).split()[0],
                           **_preferences(user).model_dump()}
    mode = req.mode or user.advisor_mode
    user_id, chat_id, chat_title = user.id, chat_row.id, chat_row.title

    async def event_stream():
        # One message's worth of data, collected from the events for saving
        text, steps, news_items, allocation, followups = [], {}, [], None, []
        quant_cards: dict[str, dict] = {}  # risk / backtest / stress widgets
        new_profile, done, turn_trace = None, False, None
        started, first_token = time.perf_counter(), None

        try:
            async with session.lock:
                yield f"data: {json.dumps({'type': 'session', 'session': {'id': chat_id, 'title': chat_title}})}\n\n"
                async with aclosing(agent.run_turn(session, req.message, mode)) as turn:
                    async for event in turn:
                        kind = event["type"]
                        if kind == "text":
                            if first_token is None:
                                first_token = round((time.perf_counter() - started) * 1000)
                            text.append(event["text"])
                        elif kind == "tool_start":
                            steps[event["id"]] = {"label": event["label"], "summary": None, "ok": None}
                        elif kind == "tool_end":
                            steps[event["id"]].update(summary=event["summary"], ok=event["ok"])
                        elif kind == "news":
                            seen = {a["url"] for a in news_items}
                            news_items += [a for a in event["articles"] if a["url"] not in seen]
                        elif kind == "allocation":
                            allocation = event["allocation"]
                        elif kind in ("risk", "backtest", "stress"):
                            quant_cards[kind] = event[kind]
                        elif kind == "followups":
                            followups = event["items"]
                        elif kind == "profile":
                            new_profile = event["profile"]
                        elif kind == "trace":
                            turn_trace = event["trace"]
                        elif kind == "done":
                            done = True
                        yield f"data: {json.dumps(event, default=str)}\n\n"
        finally:  # also when the browser disconnects: keep a finished answer, drop an unfinished new chat
            CHAT_LATENCY.append((first_token, round((time.perf_counter() - started) * 1000)))
            _save_turn(user_id, chat_id, is_new, done, req.message, "".join(text), list(steps.values()),
                       followups, {"news": news_items, "allocation": allocation, **quant_cards}, new_profile, turn_trace)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _save_turn(user_id, chat_id, is_new, done, question, answer, steps, followups, cards, new_profile,
               turn_trace=None) -> None:
    """Persist a finished turn. A failed turn is not saved (the agent rolled it back too);
    a brand-new thread whose first turn failed is removed."""
    # Its own DB session: the request's session may already be closed while streaming.
    with SessionLocal() as db:
        chat_row = db.get(ChatSession, chat_id)
        if chat_row is None:
            return  # deleted while answering
        if not done:
            if is_new and not chat_row.messages:
                db.delete(chat_row)
                db.commit()
                agent.SESSIONS.pop(chat_id, None)
            return
        attachments = {k: v for k, v in cards.items() if v}  # news, allocation and quant widgets
        db.add_all([
            ChatMessage(session_id=chat_id, role="user", content=question),
            ChatMessage(session_id=chat_id, role="assistant", content=answer, tool_steps=steps,
                        suggested_followups=followups, attachments=attachments, trace=turn_trace),
        ])
        chat_row.updated_at = datetime.now(timezone.utc)
        if new_profile:
            user = db.get(User, user_id)
            for k in ("experience_level", "risk_tolerance", "investment_horizon"):
                setattr(user, k, new_profile.get(k))
        db.commit()


# ---------------------------------------------------------------------------
# Saved portfolios
# ---------------------------------------------------------------------------
@app.post("/api/quant/stress-test")
def what_if_stress_test(body: StressTestIn, user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> dict:
    """A what-if shock on the user's latest saved portfolio (or the demo split). Pure quant.py math."""
    saved = db.scalars(select(SavedPortfolio).where(SavedPortfolio.user_id == user.id)
                       .order_by(SavedPortfolio.created_at.desc(), SavedPortfolio.id.desc()).limit(1)).first()
    lines = [{"coin_id": l["coin_id"], "symbol": l["symbol"], "usd": float(l["usd"])}
             for l in ((saved.allocation_data or {}).get("lines") or [])] if saved else []
    source = f"Your saved portfolio \"{saved.name}\"" if lines else "Demo portfolio ($10,000, medium risk)"
    result = quant.what_if(body.scenario_id, lines or quant.DEMO_PORTFOLIO)
    return {**result, "portfolio_source": source, "disclaimer": committee.DISCLAIMER}


@app.get("/api/portfolios", response_model=list[PortfolioOut])
def list_portfolios(user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> list[SavedPortfolio]:
    return list(db.scalars(select(SavedPortfolio).where(SavedPortfolio.user_id == user.id)
                           .order_by(SavedPortfolio.created_at.desc())))


@app.post("/api/portfolios", response_model=PortfolioOut, status_code=201)
def save_portfolio(body: PortfolioIn, user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> SavedPortfolio:
    a = body.allocation
    row = SavedPortfolio(user_id=user.id, name=body.name.strip(), investment_amount=a.investment_amount_usd,
                         risk_tier=a.risk_tolerance, mode=a.mode, allocation_data=a.model_dump())
    db.add(row)
    db.commit()
    return row


@app.delete("/api/portfolios/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: int, user: User = Depends(get_current_user), db: DB = Depends(get_db)) -> None:
    row = db.get(SavedPortfolio, portfolio_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Portfolio not found.")
    db.delete(row)
    db.commit()


# In production the built React app is served by this same server
# (one URL, no CORS). In development Vite serves it on :5173 instead.
_dist = FsPath(__file__).resolve().parent.parent / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="frontend")
