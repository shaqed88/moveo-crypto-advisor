"""HTTP endpoints used by the Market & News and Portfolio Simulator tabs.

Uses FastAPI's TestClient with the tool functions stubbed: this checks
routing, validation and error mapping, not the external APIs.
"""

from fastapi.testclient import TestClient

import main
import tools
from schemas import AllocationLine, CoinSnapshot, NewsArticle, PortfolioAllocation

client = TestClient(main.app)

BTC = CoinSnapshot(id="bitcoin", symbol="BTC", name="Bitcoin", price_usd=45000.0)
ARTICLE = NewsArticle(title="t", source="Decrypt", published_at="2026-12-16 04:00 UTC", summary="s",
                      url="https://ex.com")


def test_market_returns_top_coins(monkeypatch):
    async def top(limit):
        assert limit == 5
        return {}, [BTC]

    monkeypatch.setattr(tools, "get_top_market_coins", top)
    r = client.get("/api/market?limit=5")
    assert r.status_code == 200 and r.json()[0]["symbol"] == "BTC"


def test_news_passes_filters_and_rejects_bad_input(monkeypatch):
    import news_aggregator

    seen = {}

    async def news(**kw):
        seen.update(kw)
        return {"articles": [{**ARTICLE.model_dump(), "id": "a1", "coins": ["ETH"], "sentiment": "Bullish"}]}

    monkeypatch.setattr(news_aggregator, "get_news", news)
    out = client.get("/api/news?category=ETH&limit=3&source=Decrypt&sentiment=Bullish").json()
    assert out[0]["source"] == "Decrypt" and out[0]["sentiment"] == "Bullish" and out[0]["coins"] == ["ETH"]
    assert seen == {"category": "ETH", "limit": 3, "source": "Decrypt", "coin": "ALL", "sentiment_label": "Bullish"}
    assert client.get("/api/news?category=../etc").status_code == 422
    assert client.get("/api/news?sentiment=Euphoric").status_code == 422


def test_portfolio_validates_and_calculates(monkeypatch):
    async def calc(amount, risk, mode="lump_sum", dca_months=None):
        line = AllocationLine(coin_id="bitcoin", symbol="BTC", name="Bitcoin", percent=100, usd=amount,
                              price_usd=45000.0, quantity=amount / 45000.0, role="core")
        return PortfolioAllocation(investment_amount_usd=amount, risk_tolerance=risk, lines=[line],
                                   rationale="r", prices_source="stub", fetched_at="now")

    monkeypatch.setattr(tools, "calculate_portfolio_allocation", calc)
    r = client.post("/api/portfolio", json={"investment_amount_usd": 5000, "risk_tolerance": "high"})
    assert r.status_code == 200 and r.json()["lines"][0]["usd"] == 5000
    assert client.post("/api/portfolio", json={"investment_amount_usd": -1, "risk_tolerance": "low"}).status_code == 422
    assert client.post("/api/portfolio", json={"investment_amount_usd": 10, "risk_tolerance": "yolo"}).status_code == 422


def test_outage_maps_to_503(monkeypatch):
    async def down(*_args):
        raise tools.MarketDataError("HTTP 429")

    monkeypatch.setattr(tools, "get_top_market_coins", down)
    r = client.get("/api/market")
    assert r.status_code == 503 and "temporarily unavailable" in r.json()["detail"]
