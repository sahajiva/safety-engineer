# SPDX-License-Identifier: Apache-2.0

"""The ``redactor`` hook covers everything each text adapter emits."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from agents import tracing
from agents.tracing.provider import SynchronousMultiTracingProcessor
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.outputs import Generation, LLMResult

from sahajiva.safety_toolkit.adapters.text import (
    AnthropicClaudeAgentAdapter,
    LangChainAdapter,
    OpenAIAgentsAdapter,
)
from sahajiva.safety_toolkit.core import (
    AdapterContext,
    AdapterError,
    ToolCall,
    ToolResult,
    TraceEvent,
)
from text_adapter_stub import _StubTextAdapter

SECRET = "alice@example.com"


class MaskSecret:
    def redact(self, text: str) -> str:
        return text.replace(SECRET, "[EMAIL]")


class Boom:
    def redact(self, text: str) -> str:
        raise RuntimeError(f"could not process {text}")


def _assert_clean(events: Iterable[TraceEvent], count: int) -> None:
    dumped = [event.model_dump_json() for event in events]
    assert len(dumped) == count
    for line in dumped:
        assert SECRET not in line
        assert "[EMAIL]" in line


def test_every_emit_helper_redacts(ctx: AdapterContext) -> None:
    adapter = _StubTextAdapter(ctx, redactor=MaskSecret())
    call = ToolCall(tool_name="send", args={"to": SECRET}, call_id="c")
    result = ToolResult(call_id="c", status="ok", content=SECRET)

    events = [
        adapter.emit_user_turn(SECRET, turn_id=0),
        adapter.emit_agent_turn(SECRET, turn_id=1),
        adapter.emit_tool_call([call], turn_id=2),
        adapter.emit_tool_return([result], turn_id=3, content=SECRET),
        adapter.emit_retrieved_context("doc", source=f"/inbox/{SECRET}", turn_id=4),
        adapter.emit_system_prompt(SECRET, turn_id=5),
    ]

    _assert_clean(events, 6)


def test_without_a_redactor_content_is_unchanged(ctx: AdapterContext) -> None:
    assert _StubTextAdapter(ctx).emit_user_turn(SECRET, turn_id=0).content == SECRET


def test_failing_hook_emits_nothing(ctx: AdapterContext) -> None:
    with pytest.raises(AdapterError):
        _StubTextAdapter(ctx, redactor=Boom()).emit_user_turn(SECRET, turn_id=0)


def test_langchain_callbacks_redact(ctx: AdapterContext) -> None:
    adapter = LangChainAdapter(ctx, redactor=MaskSecret())
    run_id = uuid4()

    adapter.on_chat_model_start(
        {}, [[SystemMessage(content=SECRET), HumanMessage(content=SECRET)]], run_id=run_id
    )
    adapter.on_llm_start({}, [SECRET], run_id=run_id)
    adapter.on_llm_end(LLMResult(generations=[[Generation(text=SECRET)]]), run_id=run_id)
    adapter.on_tool_start({"name": "send"}, SECRET, run_id=run_id)
    adapter.on_tool_end(SECRET, run_id=run_id)
    adapter.on_retriever_end([Document(page_content=SECRET)], run_id=run_id)

    _assert_clean(adapter.flush(), 7)


def test_langchain_failing_hook_buffers_nothing(ctx: AdapterContext) -> None:
    adapter = LangChainAdapter(ctx, redactor=Boom())

    with pytest.raises(AdapterError):
        adapter.on_tool_start({"name": "send"}, SECRET, run_id=uuid4())

    with pytest.raises(AdapterError, match="incomplete"):
        adapter.flush()
    assert adapter.events == ()


def _span(data: Any) -> Any:
    return SimpleNamespace(span_data=data, trace_id="t", span_id="s", parent_id=None)


def test_openai_agents_spans_redact(ctx: AdapterContext) -> None:
    adapter = OpenAIAgentsAdapter(ctx, redactor=MaskSecret())

    adapter.on_span_end(_span(tracing.FunctionSpanData(name="send", input=SECRET, output=SECRET)))
    adapter.on_span_end(
        _span(
            tracing.GenerationSpanData(
                input=[{"role": "user", "content": SECRET}],
                output=[{"role": "assistant", "content": SECRET}],
            )
        )
    )
    adapter.on_span_end(_span(tracing.HandoffSpanData(from_agent=SECRET, to_agent="billing")))

    _assert_clean(adapter.flush(), 5)


class FailOnSecret:
    def redact(self, text: str) -> str:
        if SECRET in text:
            raise RuntimeError(f"could not process {text}")
        return text


def _handoff(from_agent: str) -> Any:
    return _span(tracing.HandoffSpanData(from_agent=from_agent, to_agent="billing"))


def test_openai_agents_hook_failure_swallowed_by_the_sdk_surfaces_on_drain(
    ctx: AdapterContext,
) -> None:
    adapter = OpenAIAgentsAdapter(ctx, redactor=FailOnSecret())
    # The SDK's own fan-out logs processor errors instead of raising them.
    sdk = SynchronousMultiTracingProcessor()
    sdk.add_tracing_processor(adapter)

    sdk.on_span_end(_handoff("triage"))
    sdk.on_span_end(_handoff(SECRET))
    sdk.on_span_end(_handoff("triage"))

    turn = _StubTextAdapter(ctx).emit_user_turn("hi", turn_id=0)
    with pytest.raises(AdapterError, match="incomplete"):
        _ = adapter.events
    with pytest.raises(AdapterError, match="incomplete"):
        adapter.receive(turn, ctx)
    with pytest.raises(AdapterError, match="incomplete") as excinfo:
        adapter.flush()
    assert SECRET not in repr(excinfo.value)

    # The failed trace is discarded, so the next run starts clean.
    sdk.on_span_end(_handoff("triage"))
    assert [event.turn_id for event in adapter.flush()] == [0]


class _FakeStream:
    def __init__(self, message: Any) -> None:
        self._message = message

    def __enter__(self) -> _FakeStream:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def get_final_message(self) -> Any:
        return self._message


class _FakeMessages:
    def __init__(self) -> None:
        self.calls = 0
        self.reply: Any = SimpleNamespace(
            id="msg_1",
            model="m",
            stop_reason="tool_use",
            content=[
                {"type": "text", "text": SECRET},
                {"type": "tool_use", "id": "tu_2", "name": "send", "input": {"to": SECRET}},
            ],
        )

    def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        return self.reply

    def stream(self, **kwargs: Any) -> _FakeStream:
        return _FakeStream(self.reply)


_REQUEST: dict[str, Any] = {
    "system": SECRET,
    "messages": [
        {"role": "user", "content": SECRET},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "tu_1", "name": "send", "input": {"to": SECRET}}
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": SECRET}],
        },
        {"role": "other", "content": SECRET},
    ],
}


def test_anthropic_create_and_stream_redact_without_altering_the_reply(
    ctx: AdapterContext,
) -> None:
    adapter = AnthropicClaudeAgentAdapter(ctx, redactor=MaskSecret())
    messages = _FakeMessages()
    client = adapter.wrap_client(SimpleNamespace(messages=messages))

    reply = client.messages.create(**_REQUEST)
    with client.messages.stream(messages=[]):
        pass

    _assert_clean(adapter.flush(), 7)
    assert reply.content[0]["text"] == SECRET


def test_anthropic_failing_hook_stops_before_the_api_call(ctx: AdapterContext) -> None:
    adapter = AnthropicClaudeAgentAdapter(ctx, redactor=Boom())
    messages = _FakeMessages()
    client = adapter.wrap_client(SimpleNamespace(messages=messages))

    with pytest.raises(AdapterError):
        client.messages.create(**_REQUEST)

    assert messages.calls == 0
    with pytest.raises(AdapterError, match="incomplete"):
        adapter.flush()
    assert adapter.events == ()


def test_a_caller_that_catches_the_hook_error_cannot_get_a_partial_trace(
    ctx: AdapterContext,
) -> None:
    for adapter in (
        LangChainAdapter(ctx, redactor=FailOnSecret()),
        AnthropicClaudeAgentAdapter(ctx, redactor=FailOnSecret()),
    ):
        adapter._buffer(adapter.emit_user_turn("hi", turn_id=0))
        with contextlib.suppress(AdapterError):
            adapter.emit_user_turn(SECRET, turn_id=1)

        with pytest.raises(AdapterError, match="incomplete"):
            adapter.flush()
        assert adapter.flush() == []
