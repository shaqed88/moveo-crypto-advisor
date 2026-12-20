"""Free LLMs through OpenRouter, behind the same interface the agent already uses.

The agent, the committee and the red-team audit were written against the Anthropic SDK
(`client.beta.messages.stream`, `client.messages.parse`, `client.messages.create`). This module
provides a client with those same three calls that sends the request to OpenRouter's free
models instead, translating both ways:

    Anthropic request  (system, messages with text / tool_use / tool_result blocks, tools)
        -> OpenAI-style chat request (system message, tool_calls, role "tool" messages, functions)
        -> streamed back and rebuilt as an Anthropic-style message (text + tool_use blocks, stop_reason)

So every guardrail stays exactly as it was: the agent loop, the tool gate, the forced NFA footer and
the follow-up filter do not know which provider answered.

Which models: FREE_MODELS, a list OpenRouter tries in order ("models" fallback routing), all free
and all able to call tools. Free models come and go, so the list is an env var.

Limits to know (OpenRouter docs): free models allow 20 requests/minute and 50 requests/day per
account, or 1000/day once the account has bought $10 of credits. Hitting a limit returns HTTP 429.

Paid backup: with CLAUDE_FALLBACK=1 (and an ANTHROPIC_API_KEY), a request the free models cannot
serve (429, outage, timeout) is sent to Claude Haiku instead. Off by default: the app is free.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import os
import re
import uuid
from types import SimpleNamespace as NS
from typing import Any

import httpx

logger = logging.getLogger("advisor.free_llm")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
FREE_MODELS = [m.strip() for m in os.getenv(
    "FREE_MODELS", "prime-intellect/intellect-4:free,z-ai/glm-5.3:free,google/gemma-4-31b-it:free,"
                   "nvidia/nemotron-3.5-lightning:free,recursive/flint-v1.1:free"  # five different providers
).split(",") if m.strip()]
TIMEOUT_S = float(os.getenv("FREE_LLM_TIMEOUT_S", "60"))
RETRY_429_S = float(os.getenv("FREE_LLM_RETRY_S", "4"))

UNREACHABLE = "The free AI models could not be reached."
# We ask one model at a time and switch ourselves. OpenRouter's own fallback does not help when a model
# accepts the request and then hangs. So we wait this long for a sign of life, then ask the next model.
FIRST_DATA_S = float(os.getenv("FREE_LLM_FIRST_DATA_S", "12"))
CREATE_S = 20.0  # the same for short answers that are not streamed
NEXT_DATA_S = 45.0  # a pause this long in the middle of an answer means the connection is dead
MAX_ATTEMPTS = len(FREE_MODELS) + 1  # every model once, then one more try after a short wait
SLOW_S = 10 * 60  # a model that hung goes to the end of the line for this long
BUSY_S = 60  # the same for a model whose provider is rate-limited
_slow_until: dict[str, float] = {}


def model_order() -> list[str]:
    """Healthy models first, in the given order; then the one that has waited longest."""
    now = time.monotonic()
    return sorted(FREE_MODELS, key=lambda m: max(_slow_until.get(m, 0), now))


def _next_model(tried: list[str]) -> str:
    """The best model this question has not tried yet. When all were tried: the one that has waited longest."""
    order = model_order()
    model = next((m for m in order if m not in tried), order[0])
    tried.append(model)
    return model


def _mark_slow(models: list[str], seconds: float = SLOW_S, reason: str = "no answer in time") -> None:
    at = time.strftime("%H:%M:%S UTC", time.gmtime())
    LAST_ERROR.update({m: f"{at}: {reason}" for m in models})
    logger.warning("free models busy or not answering: %s. Trying the others first", ", ".join(models))
    for m in models:
        _slow_until[m] = time.monotonic() + seconds


def mark_empty(model: str) -> None:
    """The model answered without any text: put it at the end of the line."""
    _mark_slow([m for m in FREE_MODELS if m.split(":")[0] == model.split(":")[0]], reason="empty answer")


def _can_retry(exc: "FreeLLMError", attempt: int) -> bool:
    """Timeouts, dropped connections, 5xx and a busy model: another one may work. Daily quota, key problems: no."""
    if attempt + 1 >= MAX_ATTEMPTS:
        return False
    if exc.status == 429:
        return not exc.quota_used_up
    return exc.status not in (401, 402, 403)  # a key or account problem is the same for every model


LAST_ERROR: dict[str, Any] = {}  # recent provider failures per model, shown in /api/system for diagnosis
LAST_MODEL: dict[str, str] = {}  # which model really answered last, shown in labels and /api/system


class FreeLLMError(Exception):
    """The free models could not answer (status is the HTTP status when there was one)."""

    def __init__(self, message: str, status: int | None = None, quota_used_up: bool = False,
                 reason: str = ""):
        super().__init__(message)
        self.reason = reason  # the provider's own words: for /api/system and the log, not for the chat
        self.status = status
        self.quota_used_up = quota_used_up


def label(model: str | None = None) -> str:
    m = model or LAST_MODEL.get("model") or FREE_MODELS[0]
    return f"OpenRouter · {m} (free)"


def claude_fallback_on() -> bool:
    return os.getenv("CLAUDE_FALLBACK", "0") == "1" and bool(os.getenv("ANTHROPIC_API_KEY"))


# --- translation: Anthropic -> OpenAI ---------------------------------------------------
def _get(block: Any, key: str, default: Any = None) -> Any:
    return block.get(key, default) if isinstance(block, dict) else getattr(block, key, default)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(_get(b, "text", "") for b in content or [] if _get(b, "type") == "text")


def to_openai_messages(system: str | None, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    for m in messages:
        content = m["content"]
        if m["role"] == "assistant":
            if isinstance(content, str):
                out.append({"role": "assistant", "content": content})
                continue
            text = "".join(_get(b, "text", "") for b in content if _get(b, "type") == "text")
            calls = [{"id": _get(b, "id"), "type": "function",
                      "function": {"name": _get(b, "name"), "arguments": json.dumps(_get(b, "input") or {})}}
                     for b in content if _get(b, "type") == "tool_use"]
            msg: dict[str, Any] = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        if isinstance(content, str):
            out.append({"role": "user", "content": content})
            continue
        # A user turn: tool results become "tool" messages (they must directly follow the call)
        for b in content:
            if _get(b, "type") == "tool_result":
                result = _get(b, "content")
                result = result if isinstance(result, str) else _text_of(result)
                if _get(b, "is_error"):
                    result = f"[tool error] {result}"
                out.append({"role": "tool", "tool_call_id": _get(b, "tool_use_id"), "content": result})
        text = _text_of(content)
        if text:
            out.append({"role": "user", "content": text})
    return out


def to_openai_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t["input_schema"]}} for t in tools]


STOP_REASONS = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}


def build_message(text: str, calls: dict[int, dict[str, str]], finish: str | None, model: str) -> NS:
    """Rebuild an Anthropic-style message. Invalid tool-call JSON raises ValueError, which the
    agent loop already treats as "retry this request"."""
    content: list[NS] = [NS(type="text", text=text)] if text else []
    for i in sorted(calls):
        c = calls[i]
        args = c.get("arguments") or "{}"
        try:
            parsed = json.loads(args)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid tool arguments from {model}: {args[:120]}") from exc
        content.append(NS(type="tool_use", id=c.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                          name=c.get("name", ""), input=parsed if isinstance(parsed, dict) else {}))
    stop = "tool_use" if calls else STOP_REASONS.get(finish or "stop", "end_turn")
    return NS(content=content, stop_reason=stop, model=model)


# --- the client ---------------------------------------------------------------------
def _body(kwargs: dict[str, Any], stream: bool, model: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "models": [model],
        "messages": to_openai_messages(kwargs.get("system"), kwargs["messages"]),
        "max_tokens": min(int(kwargs.get("max_tokens", 4000)), 8000),
        "reasoning": {"effort": "low", "exclude": True},
        "stream": stream,
    }
    if tools := to_openai_tools(kwargs.get("tools")):
        body["tools"] = tools
    return body


def _headers() -> dict[str, str]:
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise FreeLLMError("The server has no OPENROUTER_API_KEY.", 401)
    return {"Authorization": f"Bearer {key}", "X-Title": "CryptoAdvisor AI"}


def _error_reason(body_text: str) -> str:
    """Only the message fields of an OpenRouter error (the full body also holds the account id)."""
    try:
        err = json.loads(body_text).get("error") or {}
        meta = err.get("metadata") or {}
        parts = [err.get("message"), meta.get("provider_name"), meta.get("raw")]
    except (ValueError, AttributeError):
        parts = ["unreadable error"]
    reason = " | ".join(str(p) for p in parts if p)[:500]
    return reason


def _raise_for(resp: httpx.Response, body_text: str) -> None:
    if resp.status_code < 400:
        return
    reason = _error_reason(body_text)
    logger.warning("OpenRouter HTTP %s: %s", resp.status_code, reason)
    if resp.status_code == 429 and "per-day" in reason:
        raise FreeLLMError("Today's free AI quota is used up (HTTP 429).", 429, quota_used_up=True, reason=reason)
    if resp.status_code == 429:
        raise FreeLLMError("The free AI models are busy or today's free quota is used up (HTTP 429).", 429, reason=reason)
    raise FreeLLMError(f"The free AI model is not available (HTTP {resp.status_code}).", resp.status_code, reason=reason)


class _Stream:
    """`async with client.beta.messages.stream(...) as s: async for ev in s: ...; await s.get_final_message()`"""

    def __init__(self, kwargs: dict[str, Any]):
        self.kwargs = kwargs
        self.text, self.calls, self.finish, self.model = "", {}, None, FREE_MODELS[0]
        self._client: httpx.AsyncClient | None = None
        self._resp: httpx.Response | None = None
        self._lines: Any = None
        self._first: dict[str, Any] | None = None

    async def __aenter__(self):
        tried: list[str] = []
        for attempt in range(MAX_ATTEMPTS):
            try:
                await self._connect(_next_model(tried))
                return self
            except FreeLLMError as exc:
                await self.__aexit__()
                if not _can_retry(exc, attempt):
                    raise
                if exc.status == 429 and attempt == MAX_ATTEMPTS - 2:  # all busy: give them a moment
                    await asyncio.sleep(RETRY_429_S)
            except BaseException:  # cancelled while connecting: __aexit__ does not run when __aenter__ fails
                await self.__aexit__()
                raise

    async def _connect(self, model: str) -> None:
        """Send the request and wait for the first piece of data, so a hung model is noticed here."""
        body = _body(self.kwargs, True, model)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_S, connect=10))
        try:
            async with asyncio.timeout(self.kwargs.get("first_data_s") or FIRST_DATA_S):
                req = self._client.build_request("POST", OPENROUTER_URL, headers=_headers(), json=body)
                self._resp = await self._client.send(req, stream=True)
                if self._resp.status_code >= 400:
                    _raise_for(self._resp, (await self._resp.aread()).decode("utf-8", "replace"))
                self._lines = self._resp.aiter_lines()
                self._first = await self._next_chunk()
        except TimeoutError as exc:
            _mark_slow(body["models"])
            raise FreeLLMError(UNREACHABLE) from exc
        except httpx.HTTPError as exc:
            _mark_slow(body["models"], BUSY_S, f"connection failed: {type(exc).__name__}")
            raise FreeLLMError(UNREACHABLE) from exc
        except FreeLLMError as exc:
            if not exc.quota_used_up:
                _mark_slow(body["models"], SLOW_S if exc.status in (400, 404) else BUSY_S, exc.reason or str(exc))
            raise

    async def _next_chunk(self) -> dict[str, Any] | None:
        """The next data chunk, or None at the end."""
        async for line in self._lines:
            if not line.startswith("data: "):
                continue  # ": OPENROUTER PROCESSING" keep-alive comments
            data = line[6:].strip()
            if data == "[DONE]":
                return None
            chunk = json.loads(data)
            if err := chunk.get("error"):
                raise FreeLLMError(f"Free AI model error: {err.get('message', err)}"[:240], err.get("code"))
            return chunk
        return None

    async def __aexit__(self, *exc):
        if self._resp is not None:
            await self._resp.aclose()
        if self._client is not None:
            await self._client.aclose()
        return False

    def __aiter__(self):
        return self._events()

    async def _events(self):
        try:
            async for piece in self._parse_lines():
                yield piece
        except (httpx.HTTPError, TimeoutError) as exc:  # the connection dropped or froze mid-answer
            raise FreeLLMError(UNREACHABLE) from exc

    async def _parse_lines(self):
        chunk = self._first
        while chunk is not None:
            self.model = chunk.get("model") or self.model
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if piece := delta.get("content"):
                    self.text += piece
                    yield NS(type="text", text=piece)
                for tc in delta.get("tool_calls") or []:
                    slot = self.calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                    slot["id"] = tc.get("id") or slot["id"]
                    fn = tc.get("function") or {}
                    slot["name"] = fn.get("name") or slot["name"]
                    slot["arguments"] += fn.get("arguments") or ""
                self.finish = choice.get("finish_reason") or self.finish
            chunk = await asyncio.wait_for(self._next_chunk(), NEXT_DATA_S)

    async def get_final_message(self) -> NS:
        LAST_MODEL["model"] = self.model
        return build_message(self.text, self.calls, self.finish, self.model)


def extract_json(text: str) -> str:
    """The JSON object in a reply that may be wrapped in ```json fences or a sentence."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


class _Messages:
    def stream(self, **kwargs: Any) -> _Stream:
        return _Stream(kwargs)

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(CREATE_S, connect=10)) as client, asyncio.timeout(CREATE_S):
                resp = await client.post(OPENROUTER_URL, headers=_headers(), json=body)
            _raise_for(resp, resp.text)
            data = resp.json()
        except asyncio.CancelledError:  # the caller's own time limit ran out
            if time.monotonic() - started > 10:
                _mark_slow(body["models"])
            raise
        except (TimeoutError, httpx.TimeoutException) as exc:
            _mark_slow(body["models"])
            raise FreeLLMError(UNREACHABLE) from exc
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            _mark_slow(body["models"], BUSY_S, f"connection failed: {type(exc).__name__}")
            raise FreeLLMError(UNREACHABLE) from exc
        except FreeLLMError as exc:
            if not exc.quota_used_up:
                _mark_slow(body["models"], SLOW_S if exc.status in (400, 404) else BUSY_S, exc.reason or str(exc))
            raise
        if err := data.get("error"):
            _mark_slow(body["models"], BUSY_S, str(err.get("message"))[:200])
            raise FreeLLMError(f"Free AI model error: {err.get('message')}"[:240], err.get("code"))
        return data

    async def create(self, **kwargs: Any) -> NS:
        tried: list[str] = []
        for attempt in range(MAX_ATTEMPTS):
            try:
                data = await self._post(_body(kwargs, False, _next_model(tried)))
                break
            except FreeLLMError as exc:
                if not _can_retry(exc, attempt):
                    raise
                if exc.status == 429 and attempt == MAX_ATTEMPTS - 2:  # all busy: give them a moment
                    await asyncio.sleep(RETRY_429_S)
        choice = data["choices"][0]
        msg = choice.get("message") or {}
        model = data.get("model") or FREE_MODELS[0]
        LAST_MODEL["model"] = model
        calls = {i: {"id": c.get("id", ""), "name": c["function"]["name"], "arguments": c["function"].get("arguments", "")}
                 for i, c in enumerate(msg.get("tool_calls") or [])}
        return build_message(msg.get("content") or "", calls, choice.get("finish_reason"), model)

    async def parse(self, *, output_format: Any, **kwargs: Any) -> NS:
        """Structured output: the schema goes in the prompt and in response_format, and the reply
        is validated with Pydantic. A reply that does not validate raises, so callers fall back."""
        schema = json.dumps(output_format.model_json_schema())
        system = (kwargs.get("system") or "") + (
            f"\n\nReply with ONE JSON object only, no prose and no code fences, matching this JSON schema:\n{schema}")
        msg = await self.create(**{**kwargs, "system": system})
        text = "".join(b.text for b in msg.content if b.type == "text")
        return NS(parsed_output=output_format.model_validate_json(extract_json(text)), stop_reason=msg.stop_reason,
                  model=msg.model)


class FreeClient:
    """Drop-in for the parts of anthropic.AsyncAnthropic this app uses."""

    def __init__(self) -> None:
        self.messages = _Messages()
        self.beta = NS(messages=self.messages)


_quota: dict[str, Any] = {"at": 0.0, "data": None}


async def quota() -> dict[str, Any] | None:
    """The account's free-model counter (used / limit / remaining today), cached for a minute."""
    if time.monotonic() - _quota["at"] < 60 and _quota["data"] is not None:
        return _quota["data"]
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
        d = resp.json().get("data") or {}
        _quota["data"] = {"free_model_daily_requests": d.get("free_model_daily_requests"),
                          "is_free_tier": d.get("is_free_tier")}
        _quota["at"] = time.monotonic()
    except Exception as exc:  # noqa: BLE001 - diagnostics only
        return {"error": str(exc)[:120]}
    return _quota["data"]
