"""Demo account seeder: runs on every startup, idempotent.

Creates the evaluator account demo@cryptoadvisor.ai (username "demo") / Demo1234! with:
  - onboarding answers (BTC, ETH, SOL / HODLer / news, charts, fun) for the Daily Dashboard,
  - an Intermediate / Medium risk / Medium-term profile in Analyst mode,
  - 2 realistic chat threads (with agent steps, sources and follow-ups),
  - 1 saved $10,000 medium-risk portfolio,
  - a handful of past dashboard votes, so the Personalization Engine has learned something to show.

Prices in the seeded content are a fixed snapshot (labelled as such), not live
data - the live app always fetches fresh prices.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

import tools
from auth import find_user, hash_password
from models import ChatMessage, ChatSession, FeedbackVote, SavedPortfolio, User

logger = logging.getLogger("advisor.seed")

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "Demo1234!"
DEMO_EMAIL = "demo@cryptoadvisor.ai"
DEMO_PROFILE = {"email": DEMO_EMAIL, "name": "Demo Investor", "interested_assets": ["BTC", "ETH", "SOL"],
                "investor_type": "hodler", "content_types": ["news", "charts", "fun"]}

SNAPSHOT_AT = "2026-12-16 05:00 UTC"
SNAPSHOT_PRICES = {"bitcoin": 44_997.0, "ethereum": 1_408.08, "solana": 55.95, "usd-coin": 0.9995}
NFA = "> ⚠️ *Not Financial Advice (NFA) — for educational purposes only.*"


def _snapshot_allocation():
    return tools.build_allocation(10_000, "medium", SNAPSHOT_PRICES,
                                  prices_source="CoinGecko snapshot (seed data)", fetched_at=SNAPSHOT_AT)


def _threads(now: datetime) -> list[dict]:
    alloc = _snapshot_allocation()
    return [
        {
            "title": "Why is BTC moving today?",
            "at": now - timedelta(hours=5),
            "messages": [
                ("user", "Why is BTC moving today?", {}),
                ("assistant",
                 "**Short version:** BTC is roughly flat on the day (**$44,997**, +0.5%) after a ~4% drop yesterday "
                 "that news tied to hotter-than-expected US producer prices.\n\n"
                 "- **The catalyst:** US producer prices fell less than expected, so markets priced in a longer "
                 "wait for rate cuts. Risk assets like crypto sold off on the headline.\n"
                 "- **Today:** a partial recovery, with no new major catalyst in the news feed.\n"
                 "- **Mood:** the Fear & Greed Index is at **6 (Extreme Fear)**, so sentiment is very fragile.\n\n"
                 "*Sources: CoinGecko and Cointelegraph, fetched 2026-12-16 05:00 UTC.*",
                 {"tool_steps": [
                     {"label": "Fetching live prices", "summary": "Fetched live BTC prices", "ok": True},
                     {"label": "Reading recent news", "summary": "Analyzed 5 recent news articles on BTC", "ok": True},
                 ],
                  "suggested_followups": ["What does Extreme Fear mean for me?", "How would DCA work here?",
                                          "Compare BTC with ETH"],
                  "attachments": {"news": [{
                      "title": "US producer prices fall less than expected as Bitcoin slides to $44K",
                      "source": "Cointelegraph", "published_at": "2026-12-15 18:10 UTC",
                      "summary": "Bitcoin fell nearly 4% as US producer prices declined less than expected.",
                      "url": "https://cointelegraph.com/", "categories": ["BTC"]}]}}),
            ],
        },
        {
            "title": "Balanced $10,000 portfolio",
            "at": now - timedelta(days=1),
            "messages": [
                ("user", "Build me a balanced $10,000 portfolio for the next 1-3 years.", {}),
                ("assistant",
                 "**Here's a balanced plan for $10,000:** 75% in the two largest assets, 15% in one established "
                 "Layer-1 and 10% kept in a stablecoin.\n\n"
                 "- **BTC 45% / ETH 30%:** the core. Deepest liquidity and longest track record.\n"
                 "- **SOL 15%:** growth exposure. It moves more than BTC in both directions.\n"
                 "- **USDC 10%:** dry powder for rebalancing or buying dips.\n"
                 "- **How to enter:** consider DCA, for example monthly buys over 6–12 months, to reduce timing risk.\n"
                 "- **Main risk:** BTC, ETH and SOL tend to fall together, so diversification inside crypto is limited.\n\n"
                 f"{NFA}",
                 {"tool_steps": [
                     {"label": "Calculating your allocation", "summary": "Calculated a $10,000 medium-risk allocation",
                      "ok": True},
                 ],
                  "suggested_followups": ["Show this as a 12-month DCA", "Explain the risks simply",
                                          "What would low risk look like?"],
                  "attachments": {"allocation": alloc.model_dump()}}),
            ],
        },
    ]


def seed_demo_account(db: Session) -> None:
    existing = find_user(db, DEMO_USERNAME)
    if existing:
        # Idempotent: never duplicates the demo data. A database seeded before the
        # dashboard existed only gets the missing email / name / quiz answers filled in.
        changed = False
        for field, value in DEMO_PROFILE.items():
            if getattr(existing, field) is None:
                setattr(existing, field, value)
                changed = True
        if _seed_votes(db, existing):
            changed = True
        if changed:
            db.commit()
        return

    now = datetime.now(timezone.utc)
    user = User(username=DEMO_USERNAME, password_hash=hash_password(DEMO_PASSWORD),
                experience_level="intermediate", risk_tolerance="medium",
                investment_horizon="medium_term", advisor_mode="analyst", **DEMO_PROFILE)
    db.add(user)
    db.flush()

    for thread in _threads(now):
        session = ChatSession(user_id=user.id, title=thread["title"], created_at=thread["at"],
                              updated_at=thread["at"])
        db.add(session)
        db.flush()
        for i, (role, content, extra) in enumerate(thread["messages"]):
            db.add(ChatMessage(session_id=session.id, role=role, content=content,
                               created_at=thread["at"] + timedelta(seconds=i * 20),
                               tool_steps=extra.get("tool_steps", []),
                               suggested_followups=extra.get("suggested_followups", []),
                               attachments=extra.get("attachments", {})))

    alloc = _snapshot_allocation()
    db.add(SavedPortfolio(user_id=user.id, name="$10,000 Medium-Risk Portfolio", investment_amount=10_000,
                          risk_tier="medium", mode="lump_sum", allocation_data=alloc.model_dump(),
                          created_at=now - timedelta(days=1)))
    _seed_votes(db, user)
    db.commit()
    logger.info("Seeded demo account '%s'", DEMO_USERNAME)


# (section, item_id, vote, item shown): an evaluator who opens "Personalization Engine" sees the
# learned likes (BTC, ETF / institutional news, HODL memes) and dislikes (security scares, DOGE)
DEMO_VOTES = [
    ("news", "demo-etf", 1, {"title": "Bitcoin ETF inflows hit a record as institutions add exposure",
                             "source": "CoinDesk", "assets": ["BTC"]}),
    ("news", "demo-eth-upgrade", 1, {"title": "Ethereum mainnet upgrade lowers layer-2 fees",
                                     "source": "Decrypt", "assets": ["ETH"]}),
    ("news", "demo-hack", -1, {"title": "DeFi lending protocol exploit drains $40M", "source": "Cointelegraph",
                               "assets": []}),
    ("news", "demo-doge", -1, {"title": "Dogecoin jumps on a celebrity post, traders pile into leverage",
                               "source": "Cointelegraph", "assets": []}),
    ("meme", "hodl-success", 1, {"top": "Didn't check the chart for a week", "bottom": "Still holding",
                                 "coins": ["BTC"]}),
    ("ai_insight", "demo-insight", 1, {"title": "AI Insight of the Day"}),
]


def _seed_votes(db: Session, user: User) -> bool:
    """Idempotent: only for a demo account that has never voted."""
    import recommender

    if db.scalar(select(FeedbackVote.id).where(FeedbackVote.user_id == user.id).limit(1)) is not None:
        return False
    now = datetime.now(timezone.utc)
    state = recommender.empty_state()
    for i, (section, item_id, vote, item) in enumerate(DEMO_VOTES):
        when = now - timedelta(days=2, minutes=i * 7)
        db.add(FeedbackVote(user_id=user.id, section=section, item_id=item_id, vote=vote, created_at=when,
                            updated_at=when, context_snapshot={"preferences": {k: DEMO_PROFILE.get(k) for k in ("interested_assets", "investor_type", "content_types")}, "item": item,
                                                               "shown_on": when.strftime("%Y-%m-%d"), "seeded": True}))
        state = recommender.update(state, recommender.features(section, item), vote)
    user.affinity_weights = state
    return True
