"""Relational models: users (+ dashboard preferences), chat sessions + messages, saved portfolios,
daily AI insights and dashboard feedback votes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # Sign-up asks for email + name. Nullable only so databases created before
    # this column existed still load (see database._add_missing_columns).
    email: Mapped[Optional[str]] = mapped_column(String(254), unique=True, index=True, nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    # Persisted profile preferences (null = not answered yet)
    experience_level: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    risk_tolerance: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    investment_horizon: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    advisor_mode: Mapped[str] = mapped_column(String(10), default="beginner")

    # Onboarding quiz -> what the Daily Dashboard shows (null = quiz not done yet)
    interested_assets: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)  # ["BTC", "ETH", "DeFi"]
    investor_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # "hodler" | "day_trader" | ...
    content_types: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)  # ["news", "charts", "social", "fun"]
    # Learned from the user's votes by recommender.py (Beta-Bernoulli arms). Null = nothing learned yet.
    affinity_weights: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    sessions: Mapped[list["ChatSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    portfolios: Mapped[list["SavedPortfolio"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    # Random string id: not guessable, so one user can't probe another's ids
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    user: Mapped[User] = relationship(back_populates="sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.id"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text)
    # [{label, summary, ok}] - the agent-step pills
    tool_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    suggested_followups: Mapped[list[str]] = mapped_column(JSON, default=list)
    # {allocation, news} - typed tool data so the cards re-render on reload
    attachments: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # "How I got this": model, tools with latency, total latency, cost (nullable: added by auto-migration)
    trace: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class SavedPortfolio(Base):
    __tablename__ = "saved_portfolios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    investment_amount: Mapped[float] = mapped_column(Float)
    risk_tier: Mapped[str] = mapped_column(String(10))
    mode: Mapped[str] = mapped_column(String(10), default="lump_sum")  # "lump_sum" | "dca"
    allocation_data: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user: Mapped[User] = relationship(back_populates="portfolios")


class DailyInsight(Base):
    """The "AI Insight of the Day": generated once per user per day, then served from here.

    One LLM call per user per day keeps a free-tier model inside its quota. prefs_hash
    makes a changed quiz answer produce a fresh insight the same day.
    """

    __tablename__ = "daily_insights"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_insight_user_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))  # UTC date, "2026-12-17"
    prefs_hash: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(80))  # which provider/model wrote it
    trace: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)  # how it was generated
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DailyMeme(Base):
    """The AI-captioned meme of the day: at most one model call per user per day (prefs_hash as for insights)."""

    __tablename__ = "daily_memes"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_meme_user_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(10))
    prefs_hash: Mapped[str] = mapped_column(String(16))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)  # the card: template, captions, why_picked, source_headline
    model: Mapped[str] = mapped_column(String(80))
    trace: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class FeedbackVote(Base):
    """A thumbs up / down on one dashboard item - the training signal.

    One row per (user, section, item): voting again changes it, clicking the same thumb
    again removes it. context_snapshot freezes what the user saw and who they were at
    that moment (preferences + the item itself), so the row is a complete training
    example even after the news feed or the user's preferences change.
    """

    __tablename__ = "feedback_votes"
    __table_args__ = (UniqueConstraint("user_id", "section", "item_id", name="uq_vote_user_item"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    section: Mapped[str] = mapped_column(String(20), index=True)  # news | prices | ai_insight | meme
    item_id: Mapped[str] = mapped_column(String(64))
    vote: Mapped[int] = mapped_column(SmallInteger)  # 1 = thumbs up, -1 = thumbs down
    context_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AnomalyAlert(Base):
    """A market move the Z-score scanner (worker.py) flagged as unusual.

    One row per coin, kind and UTC day: a coin that stays unusual all day updates its row
    instead of adding new ones.
    """

    __tablename__ = "anomaly_alerts"
    __table_args__ = (UniqueConstraint("coin_id", "kind", "day", name="uq_anomaly_coin_kind_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    coin_id: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))  # "price_move" | "volume_spike"
    z_score: Mapped[float] = mapped_column(Float)
    value: Mapped[float] = mapped_column(Float)  # the 24h % change, or volume / market cap
    message: Mapped[str] = mapped_column(String(300))
    day: Mapped[str] = mapped_column(String(10), index=True)
    # Anomaly explainer: 2 sentences linking the move to the news feeds (nullable: auto-migration)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation_model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    related_news: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
