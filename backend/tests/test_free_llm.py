"""free_llm.py: Anthropic <-> OpenAI-format translation for the free OpenRouter models (offline)."""

import asyncio
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from pydantic import BaseModel

import free_llm


def test_messages_translate_tool_calls_and_results():
    msgs = [
        {"role": "user", "content": [{"type": "text", "text": "<app_context>{}</app_context>"},
                                     {"type": "text", "text": "price of BTC?"}]},
        {"role": "assistant", "content": [NS(type="text", text="Checking."),
                                          NS(type="tool_use", id="c1", name="get_price", input={"coin_ids": ["BTC"]})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": '{"usd": 1}',
                                      "is_error": False}]},
    ]
    out = free_llm.to_openai_messages("SYS", msgs)
    assert out[0] == {"role": "system", "content": "SYS"}
    assert out[1]["role"] == "user" and "price of BTC?" in out[1]["content"]
    call = out[2]["tool_calls"][0]
    assert out[2]["content"] == "Checking." and call["id"] == "c1"
    assert json.loads(call["function"]["arguments"]) == {"coin_ids": ["BTC"]}
    assert out[3] == {"role": "tool", "tool_call_id": "c1", "content": '{"usd": 1}'}


def test_tool_error_is_marked_and_tools_convert():
    out = free_llm.to_openai_messages(None, [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "x", "content": "boom", "is_error": True}]}])
    assert out == [{"role": "tool", "tool_call_id": "x", "content": "[tool error] boom"}]
    tools = free_llm.to_openai_tools([{"name": "t", "description": "d", "input_schema": {"type": "object"}}])
    assert tools[0]["function"] == {"name": "t", "description": "d", "parameters": {"type": "object"}}


def test_build_message_stop_reasons_and_bad_json():
    m = free_llm.build_message("hi", {}, "stop", "m")
    assert m.stop_reason == "end_turn" and m.content[0].text == "hi"
    m = free_llm.build_message("", {0: {"id": "a", "name": "t", "arguments": '{"x": 1}'}}, "tool_calls", "m")
    assert m.stop_reason == "tool_use" and m.content[0].input == {"x": 1}
    assert free_llm.build_message("x", {}, "length", "m").stop_reason == "max_tokens"
    with pytest.raises(ValueError):  # the agent loop retries on ValueError
        free_llm.build_message("", {0: {"id": "a", "name": "t", "arguments": '{"x": '}}, None, "m")


def test_extract_json_strips_fences():
    assert free_llm.extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert free_llm.extract_json('Sure: {"a": {"b": 2}} done') == '{"a": {"b": 2}}'


class _Out(BaseModel):
    stance: str


def _patch_http(monkeypatch, handler):
    real = httpx.AsyncClient

    def make(*a, **kw):
        kw.pop("transport", None)
        return real(*a, transport=httpx.MockTransport(handler), **kw)
    monkeypatch.setattr(free_llm.httpx, "AsyncClient", make)
    monkeypatch.setattr(free_llm, "RETRY_429_S", 0)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")


def test_parse_validates_structured_output(monkeypatch):
    def handler(req):
        body = json.loads(req.content)
        assert body["models"] and "JSON schema" in body["messages"][0]["content"]
        return httpx.Response(200, json={"model": "z-ai/glm-5.3:free", "choices": [
            {"finish_reason": "stop", "message": {"content": '```json\n{"stance": "Balanced"}\n```'}}]})
    _patch_http(monkeypatch, handler)
    r = asyncio.run(free_llm.FreeClient().messages.parse(
        model="x", max_tokens=100, system="S", messages=[{"role": "user", "content": "u"}], output_format=_Out))
    assert r.parsed_output.stance == "Balanced" and free_llm.LAST_MODEL["model"] == "z-ai/glm-5.3:free"


def test_stream_rebuilds_text_and_tool_calls(monkeypatch):
    chunks = [
        {"model": "m1", "choices": [{"delta": {"content": "Let me "}}]},
        {"choices": [{"delta": {"content": "check."}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "t1", "function": {"name": "get_price", "arguments": '{"coin'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '_ids": ["BTC"]}'}}]},
                      "finish_reason": "tool_calls"}]},
    ]
    sse = ": OPENROUTER PROCESSING\n\n" + "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    _patch_http(monkeypatch, lambda req: httpx.Response(200, text=sse))

    async def run():
        async with free_llm.FreeClient().beta.messages.stream(model="x", max_tokens=10, system="S",
                                                              messages=[{"role": "user", "content": "q"}]) as s:
            texts = [e.text async for e in s]
            return texts, await s.get_final_message()
    texts, msg = asyncio.run(run())
    assert "".join(texts) == "Let me check." and msg.stop_reason == "tool_use"
    assert msg.content[1].name == "get_price" and msg.content[1].input == {"coin_ids": ["BTC"]}


def test_quota_error_is_clear(monkeypatch):
    _patch_http(monkeypatch, lambda req: httpx.Response(429, json={"error": {"message": "limit"}}))

    async def run():
        async with free_llm.FreeClient().beta.messages.stream(model="x", max_tokens=10,
                                                              messages=[{"role": "user", "content": "q"}]):
            pass
    with pytest.raises(free_llm.FreeLLMError) as e:
        asyncio.run(run())
    assert e.value.status == 429 and "quota" in str(e.value)


def test_claude_backup_off_by_default(monkeypatch):
    monkeypatch.delenv("CLAUDE_FALLBACK", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert free_llm.claude_fallback_on() is False
    monkeypatch.setenv("CLAUDE_FALLBACK", "1")
    assert free_llm.claude_fallback_on() is True
