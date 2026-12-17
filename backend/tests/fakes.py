"""Test doubles shared by the offline tests.

FakeClient stands in for anthropic.AsyncAnthropic: it replays scripted
assistant responses and records every request the agent sends.
"""

import asyncio
from types import SimpleNamespace as NS


class FakeStream:
    def __init__(self, message):
        self.message = message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        async def gen():
            for block in self.message.content:
                if block.type == "text":
                    yield NS(type="text", text=block.text)
        return gen()

    async def get_final_message(self):
        return self.message


class FakeClient:
    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.requests = []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs):
        # copy: the agent keeps appending to the same list afterwards
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return FakeStream(self.scripted.pop(0))


def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


def msg(content, stop):
    return NS(content=content, stop_reason=stop)


def collect(agent_module, session, text_in, mode="beginner"):
    async def run():
        return [ev async for ev in agent_module.run_turn(session, text_in, mode)]
    return asyncio.run(run())
