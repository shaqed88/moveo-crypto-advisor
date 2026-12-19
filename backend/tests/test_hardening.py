"""Edge cases: disconnects, empty AI replies, dead providers, login limits, AI budget, news direction."""

import asyncio
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

import agent
import committee
import free_llm
import main
import news_aggregator
import tools
import worker
from fakes import FakeClient, collect, msg, text

run = asyncio.run


@pytest.fixture
def client():
    main._login_failures.clear()
    with TestClient(main.app) as c:
        yield c


def _mock_http(monkeypatch, handler):
    tools._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def no_sleep(_s):
        return None
    monkeypatch.setattr(tools, "_sleep", no_sleep)


# --- login ---------------------------------------------------------------------
def _login(client, who, password):
    return client.post("/api/auth/login", json={"identifier": who, "password": password})


def test_login_is_paused_after_too_many_wrong_passwords(client, monkeypatch):
    email = f"u_{uuid.uuid4().hex[:8]}@example.com"
    body = {"name": "T", "email": email, "password": "Sup3rSecret!"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    for _ in range(main.LOGIN_MAX_FAILURES):
        assert _login(client, email, "wrong-password").status_code == 401
    assert _login(client, email, "Sup3rSecret!").status_code == 429  # even the right one waits
    monkeypatch.setattr(main, "LOGIN_WINDOW_S", 0)  # the window has passed
    assert _login(client, email, "Sup3rSecret!").status_code == 200


def test_a_good_login_resets_the_counter_and_demo_is_never_locked(client):
    for _ in range(main.LOGIN_MAX_FAILURES + 2):
        assert _login(client, "demo", "wrong-password").status_code == 401
    assert _login(client, "demo", "Demo1234!").status_code == 200


# --- the AI ----------------------------------------------------------------------
def test_empty_reply_is_retried_then_reported(monkeypatch):
    session = agent.Session()
    fake = FakeClient([msg([], "end_turn"), msg([text("Hello.")], "end_turn")])
    monkeypatch.setattr(agent, "_get_client", lambda: fake)
    events = collect(agent, session, "hi")
    assert events[-1]["type"] == "done" and len(fake.requests) == 2

    before = list(session.messages)
    fake = FakeClient([msg([], "end_turn")] * 3)
    events = collect(agent, session, "again")
    assert events[-1]["type"] == "error" and "usable answer" in events[-1]["message"]
    assert session.messages == before  # nothing half-written is kept


@pytest.mark.parametrize("stop_at, kept", [("text", False), ("done", True)])
def test_disconnect_keeps_only_a_finished_turn(monkeypatch, stop_at, kept):
    session = agent.Session()
    monkeypatch.setattr(agent, "_get_client", lambda: FakeClient([msg([text("Hello there.")], "end_turn")]))

    async def go():
        turn = agent.run_turn(session, "hi", "beginner")
        async for ev in turn:
            if ev["type"] == stop_at:
                break
        await turn.aclose()  # what happens when the browser goes away
    run(go())
    assert bool(session.messages) is kept


def test_network_failure_to_the_ai_is_translated(monkeypatch):
    def down(_req):
        raise httpx.ConnectError("no route")
    real = httpx.AsyncClient
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", lambda *a, **kw: real(transport=httpx.MockTransport(down)))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    async def go():
        async with free_llm.FreeClient().beta.messages.stream(
                model="x", max_tokens=10, messages=[{"role": "user", "content": "q"}]):
            pass
    with pytest.raises(free_llm.FreeLLMError, match="could not be reached"):
        run(go())


def test_background_ai_budget_counts_failures_and_survives_a_restart(monkeypatch):
    calls = []

    async def failing(a, related):
        calls.append(a["symbol"])
        raise RuntimeError("no model answered")

    async def feeds(force=False):
        return {"articles": [news_aggregator.normalize(f"Coin{i} surges", "Decrypt", f"https://d/{i}", "", None)
                             for i in range(8)], "sources": {}}
    monkeypatch.setattr(worker, "_llm_explanation", failing)
    monkeypatch.setattr(news_aggregator, "fetch_all", feeds)
    monkeypatch.setattr(worker, "_explained_by_ai", lambda day: 1)  # one was already used before the restart
    worker._state["explain_budget"] = ["", 0]
    alerts = [{"coin_id": f"coin{i}", "symbol": f"CN{i}X", "name": f"Coin{i}", "kind": "price_move", "z_score": 3.0,
               "value": 12.0, "message": "up"} for i in range(8)]
    run(worker.explain_all(alerts, "2099-01-01"))
    assert len(calls) == worker.EXPLAIN_PER_DAY - 1
    assert sum(a["explanation_model"] == worker.RULE_AFTER_AI_LABEL for a in alerts) == len(calls)


# --- data providers ----------------------------------------------------------------
def test_html_page_with_status_200_falls_back_to_the_recent_price(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(tools.time, "monotonic", lambda: now["t"])
    broken = {"on": False}

    def handler(_req):
        return httpx.Response(200, text="<html>maintenance</html>") if broken["on"] else httpx.Response(200, json={"v": 1})
    _mock_http(monkeypatch, handler)
    url = "https://api.coingecko.com/api/v3/x"
    assert run(tools._fetch(url, {}, 60)) == {"v": 1}
    broken["on"] = True
    now["t"] += 3600
    assert run(tools._fetch(url, {}, 60)) == {"v": 1}
    stamp = tools.datetime.strptime(tools.fetched_at(url, {}), "%Y-%m-%d %H:%M UTC")
    age = (tools.datetime.now(tools.timezone.utc).replace(tzinfo=None) - stamp).total_seconds()
    assert 3500 < age < 3720  # the real fetch time, not "now"
    now["t"] += tools.MAX_STALE_S
    with pytest.raises(tools.MarketDataError):
        run(tools._fetch(url, {}, 60))


def test_committee_needs_a_price(monkeypatch):
    async def resolved(_coin):
        return "dead-coin"

    async def prices(_ids):
        from schemas import CoinSnapshot
        return {}, [CoinSnapshot(id="dead-coin", symbol="DEAD", name="Dead", price_usd=None)]
    monkeypatch.setattr(tools, "resolve_coin_id", resolved)
    monkeypatch.setattr(tools, "get_coin_price_and_metrics", prices)
    with pytest.raises(LookupError):
        run(committee.gather_data("dead"))


# --- news ----------------------------------------------------------------------------
def test_news_outage_is_not_reported_as_no_news(monkeypatch):
    _mock_http(monkeypatch, lambda _r: httpx.Response(404))
    with pytest.raises(tools.MarketDataError):
        run(tools.get_crypto_news("BTC"))


def test_category_matches_whole_words():
    assert not tools._matches("SOL", "A new payment solution")
    assert not tools._matches("REGULATION", "Bank opens a second office")
    assert tools._matches("SOL", "SOL climbs") and tools._matches("REGULATION", "New regulations and laws")


def test_opposite_headlines_do_not_confirm_a_claim():
    arts = [news_aggregator.normalize("SEC rejects Solana ETF", "CoinDesk", "https://c/1", "", None),
            news_aggregator.normalize("Solana ETF is rejected by the SEC today", "Decrypt", "https://d/1", "", None)]
    assert news_aggregator.verify(arts, "SEC approved a Solana ETF")["status"] == "mixed"
    assert news_aggregator.verify(arts, "SEC rejects Solana ETF")["status"] == "confirmed"


def test_hebrew_claim_asks_for_english_instead_of_calling_it_a_rumor():
    out = run(agent._run_tool(agent.Session(id="t"), "verify_news_claim", {"query": "האם אושרה קרן סולנה"}))
    assert out.is_error and "English" in out.result_for_llm


# --- a free model that accepts the request and never answers ------------------------------
class _Hang(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b": OPENROUTER PROCESSING\n\n"
        await asyncio.sleep(30)


def _hanging_first_model(monkeypatch):
    seen = []

    async def handler(req):
        body = json.loads(req.content)
        seen.append(body["models"][0])
        if body["models"][0] == free_llm.FREE_MODELS[0]:
            if not body["stream"]:
                await asyncio.sleep(30)
            return httpx.Response(200, stream=_Hang())
        if body["stream"]:
            chunk = {"model": body["models"][0], "choices": [{"delta": {"content": "Hi"}, "finish_reason": "stop"}]}
            return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json={"model": body["models"][0],
                                         "choices": [{"finish_reason": "stop", "message": {"content": "Hi"}}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", lambda *a, **kw: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(free_llm, "FIRST_DATA_S", 0.1)
    monkeypatch.setattr(free_llm, "CREATE_S", 0.1)
    monkeypatch.setattr(free_llm, "_slow_until", {})
    return seen


def test_a_hung_model_is_skipped_and_stays_last_for_a_while(monkeypatch):
    seen = _hanging_first_model(monkeypatch)

    async def ask():
        async with free_llm.FreeClient().beta.messages.stream(
                model="x", max_tokens=10, messages=[{"role": "user", "content": "q"}]) as s:
            return "".join([e.text async for e in s]), (await s.get_final_message()).model
    second = free_llm.FREE_MODELS[1]
    assert run(ask()) == ("Hi", second) and seen == [free_llm.FREE_MODELS[0], second]
    assert run(ask()) == ("Hi", second) and seen[2:] == [second]  # the next question does not wait again


def test_a_hung_model_is_skipped_for_short_answers_too(monkeypatch):
    seen = _hanging_first_model(monkeypatch)
    out = run(free_llm.FreeClient().messages.create(model="x", max_tokens=10, messages=[{"role": "user", "content": "q"}]))
    assert out.content[0].text == "Hi" and seen == free_llm.FREE_MODELS[:2]


def test_a_busy_model_is_skipped_but_a_used_up_quota_stops_at_once(monkeypatch):
    seen, message = [], {"text": "Provider returned error"}

    def handler(req):
        first = json.loads(req.content)["models"][0]
        seen.append(first)
        if first == free_llm.FREE_MODELS[0]:
            return httpx.Response(429, json={"error": {"message": message["text"], "metadata": {"raw": "busy"}},
                                             "user_id": "user_secret"})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "Hi"}}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", lambda *a, **kw: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(free_llm, "RETRY_429_S", 0)
    monkeypatch.setattr(free_llm, "_slow_until", {})
    ask = dict(model="x", max_tokens=10, messages=[{"role": "user", "content": "q"}])
    assert run(free_llm.FreeClient().messages.create(**ask)).content[0].text == "Hi"
    assert seen == free_llm.FREE_MODELS[:2]
    assert free_llm.LAST_ERROR[free_llm.FREE_MODELS[0]].endswith("UTC: Provider returned error | busy")  # no account id

    seen.clear()
    free_llm._slow_until.clear()
    message["text"] = "Rate limit exceeded: free-models-per-day"
    with pytest.raises(free_llm.FreeLLMError, match="quota is used up"):
        run(free_llm.FreeClient().messages.create(**ask))
    assert len(seen) == 1


@pytest.mark.parametrize("stream", [True, False])
def test_every_model_is_tried_before_one_is_asked_twice(monkeypatch, stream):
    """Live bug: two busy models were asked again and again, and the others were never reached."""
    seen, last = [], free_llm.FREE_MODELS[-1]

    def handler(req):
        model = json.loads(req.content)["models"][0]
        seen.append(model)
        if model != last:
            return httpx.Response(429, json={"error": {"message": "busy"}})
        if stream:
            chunk = {"choices": [{"delta": {"content": "Hi"}, "finish_reason": "stop"}]}
            return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "Hi"}}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", lambda *a, **kw: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(free_llm, "RETRY_429_S", 0)
    # the last two models failed a while ago, and for longer than a busy model waits
    later = free_llm.time.monotonic() + 300
    monkeypatch.setattr(free_llm, "_slow_until", {m: later for m in free_llm.FREE_MODELS[-2:]})
    ask = dict(model="x", max_tokens=10, messages=[{"role": "user", "content": "q"}])

    async def go():
        if not stream:
            return await free_llm.FreeClient().messages.create(**ask)
        async with free_llm.FreeClient().beta.messages.stream(**ask) as s:
            async for _ in s:
                pass
            return await s.get_final_message()
    assert run(go()).content[0].text == "Hi"
    assert seen == free_llm.FREE_MODELS
