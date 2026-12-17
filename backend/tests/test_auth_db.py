"""Auth, persistence, the demo seed, follow-up chips and DCA math.

Runs against a temporary SQLite database (see conftest.py) with a scripted
fake Claude, so it needs no network and no API key.
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

import agent
import main
import tools
from fakes import FakeClient, msg, text, tool_use
from schemas import CoinSnapshot


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:  # "with" runs startup: create tables + seed demo
        yield c


def _register(client, email=None, password="Sup3rSecret!", name="Test User"):
    """Returns (email, auth headers)."""
    email = email or f"u_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    return email, {"Authorization": f"Bearer {r.json()['token']}"}


def _sse(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


# --- auth ---------------------------------------------------------------------
def test_register_with_email_and_name_then_login(client):
    email, headers = _register(client, name="Ada Lovelace")
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["email"] == email and me["name"] == "Ada Lovelace"
    assert me["username"] == email.split("@")[0]  # internal username derived from the email
    assert me["profile"]["risk_tolerance"] is None and me["preferences"]["investor_type"] is None

    # Login with the email (any case) ...
    r = client.post("/api/auth/login", json={"identifier": email.upper(), "password": "Sup3rSecret!"})
    assert r.status_code == 200 and r.json()["token"]
    # ... or with "email" / "username" as the field name
    assert client.post("/api/auth/login", json={"email": email, "password": "Sup3rSecret!"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": me["username"], "password": "Sup3rSecret!"}).status_code == 200


def test_same_email_prefix_gets_a_unique_username(client):
    tag = uuid.uuid4().hex[:6]
    _, h1 = _register(client, email=f"sam{tag}@one.com")
    _, h2 = _register(client, email=f"sam{tag}@two.com")
    u1 = client.get("/api/auth/me", headers=h1).json()["username"]
    u2 = client.get("/api/auth/me", headers=h2).json()["username"]
    assert u1 == f"sam{tag}" and u2 == f"sam{tag}2"


def test_wrong_password_and_duplicate_and_weak_input(client):
    email, _ = _register(client)
    bad = client.post("/api/auth/login", json={"identifier": email, "password": "wrong-password"})
    assert bad.status_code == 401
    missing = client.post("/api/auth/login", json={"identifier": "nobody@here.com", "password": "whatever1"})
    assert missing.json()["detail"] == bad.json()["detail"]  # no account enumeration
    dup = {"name": "X", "email": email.upper(), "password": "Another1!"}
    assert client.post("/api/auth/register", json=dup).status_code == 409  # emails are case-insensitive
    assert client.post("/api/auth/register", json={"name": "X", "email": "not-an-email", "password": "Another1!"}).status_code == 422
    assert client.post("/api/auth/register", json={"name": "X", "email": "a@b.co", "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json={"name": "", "email": "a@b.co", "password": "Another1!"}).status_code == 422


def test_protected_routes_need_a_valid_token(client):
    assert client.get("/api/sessions").status_code == 401
    assert client.get("/api/sessions", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401


def test_password_is_hashed_not_stored(client):
    from database import SessionLocal
    from auth import find_user

    username, _ = _register(client, password="PlainText123!")
    with SessionLocal() as db:
        stored = find_user(db, username).password_hash
    assert stored.startswith("$2b$") and "PlainText123!" not in stored


# --- seeded demo account ------------------------------------------------------
def test_demo_account_is_seeded(client):
    r = client.post("/api/auth/login", json={"username": "demo", "password": "Demo1234!"})
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["profile"]["risk_tolerance"] == "medium" and user["advisor_mode"] == "analyst"
    headers = {"Authorization": f"Bearer {r.json()['token']}"}

    sessions = client.get("/api/sessions", headers=headers).json()
    assert len(sessions) >= 2
    msgs = client.get(f"/api/sessions/{sessions[0]['id']}/messages", headers=headers).json()
    assert msgs[1]["tool_steps"] and msgs[1]["suggested_followups"]

    portfolios = client.get("/api/portfolios", headers=headers).json()
    assert portfolios[0]["investment_amount"] == 10_000 and portfolios[0]["risk_tier"] == "medium"


# --- profile + portfolios -----------------------------------------------------
def test_profile_update_persists(client):
    _, headers = _register(client)
    r = client.put("/api/profile", headers=headers,
                   json={"experience_level": "beginner", "risk_tolerance": "low", "advisor_mode": "analyst"})
    assert r.status_code == 200
    me = client.get("/api/auth/me", headers=headers).json()
    assert me["profile"]["risk_tolerance"] == "low" and me["advisor_mode"] == "analyst"
    assert client.put("/api/profile", headers=headers, json={"risk_tolerance": "yolo"}).status_code == 422


def test_portfolios_are_private_to_their_owner(client):
    alloc = tools.build_allocation(1000, "low", {"bitcoin": 50000, "ethereum": 2000, "usd-coin": 1.0},
                                   prices_source="test", fetched_at="now")
    _, alice = _register(client)
    _, bob = _register(client)
    saved = client.post("/api/portfolios", headers=alice,
                        json={"name": "Starter", "allocation": alloc.model_dump()}).json()
    assert client.get("/api/portfolios", headers=bob).json() == []
    assert client.delete(f"/api/portfolios/{saved['id']}", headers=bob).status_code == 404
    assert client.delete(f"/api/portfolios/{saved['id']}", headers=alice).status_code == 204


# --- chat persistence ---------------------------------------------------------
BTC = CoinSnapshot(id="bitcoin", symbol="BTC", name="Bitcoin", price_usd=50000.0, change_24h_pct=1.5)


def test_chat_creates_a_session_and_saves_both_messages(client, monkeypatch):
    fake = FakeClient([
        msg([tool_use("t1", "get_coin_price_and_metrics", {"coin_ids": ["BTC"]})], "tool_use"),
        msg([text('**Short version:** BTC is $50,000.\n<followups>["Compare with ETH", "Explain the risks"]'
                  "</followups>")], "end_turn"),
    ])
    monkeypatch.setattr(agent, "_client", fake)

    async def prices(ids):
        return {"source": "stub", "coins": [BTC.model_dump()]}, [BTC]

    monkeypatch.setattr(tools, "get_coin_price_and_metrics", prices)
    _, headers = _register(client)

    events = _sse(client.post("/api/chat", headers=headers, json={"message": "What's the BTC price?"}))
    assert events[0]["type"] == "session"
    shown = "".join(e["text"] for e in events if e["type"] == "text")
    assert "<followups>" not in shown and shown.startswith("**Short version:**")
    assert next(e for e in events if e["type"] == "followups")["items"] == ["Compare with ETH", "Explain the risks"]

    sessions = client.get("/api/sessions", headers=headers).json()
    assert sessions[0]["title"] == "What's the BTC price?"
    saved = client.get(f"/api/sessions/{sessions[0]['id']}/messages", headers=headers).json()
    assert [m["role"] for m in saved] == ["user", "assistant"]
    assert saved[1]["tool_steps"][0]["summary"] == "Fetched live BTC prices"
    assert saved[1]["suggested_followups"] == ["Compare with ETH", "Explain the risks"]


def test_failed_turn_is_not_saved(client, monkeypatch):
    class Boom:
        beta = None  # any attribute access on .messages fails -> unexpected error path

    monkeypatch.setattr(agent, "_client", Boom())
    _, headers = _register(client)
    events = _sse(client.post("/api/chat", headers=headers, json={"message": "hello"}))
    assert events[-1]["type"] == "error"
    assert client.get("/api/sessions", headers=headers).json() == []


def test_users_cannot_read_each_others_chats(client):
    login = client.post("/api/auth/login", json={"username": "demo", "password": "Demo1234!"}).json()
    demo_session = client.get("/api/sessions", headers={"Authorization": f"Bearer {login['token']}"}).json()[0]
    _, other = _register(client)
    assert client.get(f"/api/sessions/{demo_session['id']}/messages", headers=other).status_code == 404
    assert client.post("/api/chat", headers=other,
                       json={"session_id": demo_session["id"], "message": "hi"}).status_code == 404


# --- follow-up filter (token-by-token streaming) ------------------------------
def test_followup_tag_is_hidden_even_when_split_across_chunks():
    answer = 'BTC is up.\n<followups>["A", "B", "C"]</followups>'
    f = agent.FollowupFilter()
    shown = "".join(f.feed(answer[i:i + 3]) for i in range(0, len(answer), 3))
    rest, items = f.finish()
    assert shown + rest == "BTC is up.\n" and items == ["A", "B", "C"]


def test_text_that_only_looks_like_the_tag_is_released():
    f = agent.FollowupFilter()
    shown = f.feed("a < b and <fo")
    rest, items = f.finish()
    assert shown + rest == "a < b and <fo" and items == []


def test_default_followups_match_the_users_language():
    assert agent.default_followups("מה המחיר של ביטקוין?")[0] == "תסביר את זה בפשטות"
    assert agent.default_followups("price of btc?")[0] == "Explain that more simply"


# --- DCA math -----------------------------------------------------------------
@pytest.mark.parametrize("amount,months", [(10_000, 12), (1_234.57, 6), (999.99, 12)])
def test_dca_plan_sums_to_the_exact_amount(amount, months):
    alloc = tools.build_allocation(amount, "medium",
                                   {"bitcoin": 45000, "ethereum": 1400, "solana": 56, "usd-coin": 1.0},
                                   prices_source="test", fetched_at="now")
    plan = tools.build_dca_plan(alloc, months)
    assert round(plan.monthly_usd * (months - 1) + plan.final_month_usd, 2) == alloc.investment_amount_usd
    for line, dca_line in zip(alloc.lines, plan.lines):
        assert round(dca_line.monthly_usd * (months - 1) + dca_line.final_month_usd, 2) == line.usd
