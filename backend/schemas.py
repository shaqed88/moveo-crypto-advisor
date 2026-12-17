"""Pydantic models shared by the API layer, the agent and the tools.

Why Pydantic everywhere: the LLM produces tool arguments as JSON. We never
trust that JSON blindly - every tool input is validated against one of the
models below before the tool runs (see agent.py -> _run_tool).
"""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

ExperienceLevel = Literal["beginner", "intermediate", "advanced"]
RiskTolerance = Literal["low", "medium", "high"]
InvestmentHorizon = Literal["short_term", "medium_term", "long_term"]


# ---------------------------------------------------------------------------
# User profile (session state)
# ---------------------------------------------------------------------------
class UserProfile(BaseModel):
    experience_level: Optional[ExperienceLevel] = None
    risk_tolerance: Optional[RiskTolerance] = None
    investment_horizon: Optional[InvestmentHorizon] = None
    preferred_currency: Literal["USD"] = "USD"

    def is_complete(self) -> bool:
        return None not in (self.experience_level, self.risk_tolerance, self.investment_horizon)


class CoinPriceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coin_ids: list[str] = Field(min_length=1, max_length=10)


class TopCoinsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=10, ge=1, le=50)


class TrendingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UpdateProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experience_level: Optional[ExperienceLevel] = None
    risk_tolerance: Optional[RiskTolerance] = None
    investment_horizon: Optional[InvestmentHorizon] = None


class VerifyClaimInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=3, max_length=300)


class NewsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(default="ALL", min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    limit: int = Field(default=5, ge=1, le=10)


InvestMode = Literal["lump_sum", "dca"]


class AllocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investment_amount_usd: float = Field(gt=0, le=10_000_000)
    risk_tolerance: RiskTolerance
    mode: InvestMode = "lump_sum"
    dca_months: Optional[Literal[6, 12]] = None  # used when mode == "dca" (default 12)


# Quant engine inputs (shared by the REST endpoints and the Claude tools)
QuantWindow = Literal[90, 180]


class CommitteeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coin: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9 ._-]+$")


class RemixIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    tone: Literal["analyst", "degen", "sarcastic"] = "degen"
    top_text: str = Field(default="", max_length=120)
    bottom_text: str = Field(default="", max_length=120)


class StressTestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_id: Literal["btc_drop_30", "rate_hike_shock", "exchange_collapse", "altcoin_winter"]


class RiskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investment_amount_usd: float = Field(gt=0, le=10_000_000)
    risk_tolerance: RiskTolerance
    window_days: QuantWindow = 180


class BacktestInput(RiskInput):
    frequency: Literal["biweekly", "monthly"] = "monthly"


class StressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    investment_amount_usd: float = Field(gt=0, le=10_000_000)
    risk_tolerance: RiskTolerance


# ---------------------------------------------------------------------------
# Market data returned by the tools (and sent to the UI sidebar)
# ---------------------------------------------------------------------------
class CoinSnapshot(BaseModel):
    id: str
    symbol: str
    name: str
    price_usd: Optional[float] = None
    change_24h_pct: Optional[float] = None
    market_cap_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    market_cap_rank: Optional[int] = None
    image: Optional[str] = None


class NewsArticle(BaseModel):
    title: str
    source: str
    published_at: str
    summary: str
    url: str
    categories: str = ""
    # Filled by the multi-source aggregator (news_aggregator.py)
    id: Optional[str] = None
    coins: list[str] = []
    sentiment: Optional[Literal["Bullish", "Bearish", "Neutral"]] = None


class FearGreed(BaseModel):
    value: int  # 0 = extreme fear, 100 = extreme greed
    classification: str
    updated_at: str


class AllocationLine(BaseModel):
    coin_id: str
    symbol: str
    name: str
    percent: int
    usd: float
    price_usd: float
    quantity: float
    role: str


class DcaLine(BaseModel):
    symbol: str
    monthly_usd: float
    final_month_usd: float  # absorbs the cent remainder


class DcaPlan(BaseModel):
    months: int
    monthly_usd: float
    final_month_usd: float
    lines: list[DcaLine]


class PortfolioAllocation(BaseModel):
    investment_amount_usd: float
    risk_tolerance: RiskTolerance
    lines: list[AllocationLine]
    rationale: str
    prices_source: str
    fetched_at: str
    mode: InvestMode = "lump_sum"
    dca: Optional[DcaPlan] = None


# ---------------------------------------------------------------------------
# HTTP API bodies
# ---------------------------------------------------------------------------
AdvisorMode = Literal["beginner", "analyst"]


class ChatRequest(BaseModel):
    session_id: Optional[str] = Field(default=None, max_length=32)  # omitted -> a new titled session
    message: str = Field(min_length=1, max_length=4000)
    mode: Optional[AdvisorMode] = None  # omitted -> the user's saved mode


# --- Auth & persisted user data ---------------------------------------------
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$"  # shape check only; no mail is sent


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=72)  # bcrypt uses at most 72 bytes


class LoginIn(BaseModel):
    """Sign in with an email or a username (the demo account's 'demo' keeps working)."""

    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(min_length=1, max_length=254, validation_alias=AliasChoices("identifier", "email", "username"))
    password: str = Field(min_length=1, max_length=72)


# Onboarding quiz answers (the Moveo brief's 3 questions)
Asset = Literal["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "DeFi"]
InvestorType = Literal["hodler", "day_trader", "swing_trader", "nft_collector"]
ContentType = Literal["news", "charts", "social", "fun"]


class Preferences(BaseModel):
    interested_assets: list[Asset] = []
    investor_type: Optional[InvestorType] = None
    content_types: list[ContentType] = []

    def is_complete(self) -> bool:
        return bool(self.interested_assets and self.investor_type and self.content_types)


class UserOut(BaseModel):
    username: str
    email: Optional[str] = None
    name: Optional[str] = None
    profile: UserProfile
    preferences: Preferences
    advisor_mode: AdvisorMode
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    user: UserOut


class ProfileIn(BaseModel):
    """PUT /api/profile - only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")
    experience_level: Optional[ExperienceLevel] = None
    risk_tolerance: Optional[RiskTolerance] = None
    investment_horizon: Optional[InvestmentHorizon] = None
    advisor_mode: Optional[AdvisorMode] = None
    interested_assets: Optional[list[Asset]] = Field(default=None, min_length=1, max_length=8)
    investor_type: Optional[InvestorType] = None
    content_types: Optional[list[ContentType]] = Field(default=None, min_length=1, max_length=4)
    # Echoed back by clients that send the whole profile they received. Only USD exists,
    # so it is accepted and ignored instead of failing the request.
    preferred_currency: Optional[Literal["USD"]] = None


DashboardSection = Literal["news", "prices", "ai_insight", "meme"]


class VoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: DashboardSection
    item_id: str = Field(min_length=1, max_length=64)
    vote: Literal[1, -1, 0]  # 0 = take my vote back
    item: dict[str, Any] = Field(default_factory=dict)  # what was shown (title, caption...) for the snapshot


class VoteOut(BaseModel):
    section: DashboardSection
    item_id: str
    vote: int
    updated_at: datetime


class SessionOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    tool_steps: list[dict[str, Any]]
    suggested_followups: list[str]
    attachments: dict[str, Any]
    trace: Optional[dict[str, Any]] = None
    created_at: datetime


class PortfolioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    allocation: PortfolioAllocation  # exactly what /api/portfolio returned


class PortfolioOut(BaseModel):
    id: int
    name: str
    investment_amount: float
    risk_tier: RiskTolerance
    mode: InvestMode
    allocation_data: PortfolioAllocation
    created_at: datetime


class TickerResponse(BaseModel):
    coins: list[CoinSnapshot]
    fear_greed: Optional[FearGreed] = None
    updated_at: str
