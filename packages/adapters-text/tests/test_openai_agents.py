# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.adapters.text.openai_agents.OpenAIAgentsAdapter`.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
adapters-text/03-openai-agents-handler.md`` §5 plus the orchestrator
brief for se-2qj):

* AC1 -- ``OpenAIAgentsAdapter`` inherits from both
  :class:`agents.tracing.TracingProcessor` and :class:`TextAdapterBase`.
  Verified by ``isinstance`` checks.
* AC2 -- the adapter satisfies the structural :class:`Adapter`
  protocol. Verified at runtime via ``@runtime_checkable``; pyright
  enforces it statically at the package level.
* AC3 -- a synthetic span sequence (reply -> function -> reply) emits
  the right TraceEvents in the right order with continuous
  ``session_id`` / ``turn_id``.
* AC4 -- emitted TraceEvents carry the correct ``provenance_tag`` per
  the spec's mapping table. Each ``span_data`` variant produces exactly
  one TraceEvent (modulo per-input-message fan-out for generation /
  response spans).
* AC5 -- handoff events populate ``sahajiva.safety_toolkit.openai_agents.
  handoff_target`` and ``...handoff_from`` extension keys.
* AC6 -- tool call -> tool result ``call_id`` linkage is preserved
  through the span's ``span_id`` -> :class:`ToolResult.call_id`
  mapping.
* AC7 -- coverage >=90% on ``openai_agents.py`` (the orchestrator
  raised the spec's >=85% target). The test suite exercises every
  branch of every public method plus every helper function.
* AC8 -- type check passes (pyright handles this at the package level).

The synthetic-span tests below construct real
:class:`agents.tracing.AgentSpanData` / ``GenerationSpanData`` /
``FunctionSpanData`` / ``HandoffSpanData`` / ``GuardrailSpanData``
objects -- no real LLM is invoked. This keeps the suite fast and
deterministic while still exercising the exact span shape the SDK would
hand us at runtime, per the orchestrator's testing plan.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest

# The whole suite depends on the optional openai-agents extra. If the
# extra is missing, the module-level import below would fail with a
# clear ``ImportError`` from ``OpenAIAgentsAdapter``'s own guard;
# ``importorskip`` converts that into a skip so the broader test suite
# still runs without the extra installed.
pytest.importorskip("agents")

from agents import tracing  # type: ignore[import]
from agents.tracing import Span
from agents.tracing.spans import SpanImpl

from sahajiva.safety_toolkit.adapters.text import (
    OpenAIAgentsAdapter,
    TextAdapterBase,
)
from sahajiva.safety_toolkit.adapters.text.openai_agents import (
    _coerce_args,
    _coerce_text,
    _extract_output_text,
    _extract_response_output_text,
    _iter_messages,
    _message_content_as_str,
    _span_extras,
)
from sahajiva.safety_toolkit.core import (
    Adapter,
    AdapterContext,
    TraceEvent,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="sess-oai-001",
        principal_id="user:oai-test",
        auth_scope=["chat:read", "chat:write"],
        tenant_id="tenant-oai",
    )


@pytest.fixture
def adapter(ctx: AdapterContext) -> OpenAIAgentsAdapter:
    return OpenAIAgentsAdapter(ctx)


# ---------------------------------------------------------------------------
# Synthetic SDK objects.
#
# The SDK ships ``Span`` and ``span_data`` dataclasses with fields the
# test suite needs to populate without spinning up a real
# ``Runner``. The SDK's concrete ``Span`` implementation is internal
# (``agents.tracing.spans.SpanImpl``) and accepts a number of optional
# ``processor`` / ``client`` arguments we do not want to thread through;
# instead we use a small duck-typed stand-in that exposes the exact
# subset of attributes ``OpenAIAgentsAdapter.on_span_end`` reads.
# Because the adapter only ever does ``getattr`` and ``isinstance``
# checks against ``tracing.AgentSpanData`` etc., the duck type is
# behaviourally indistinguishable from a real SpanImpl for our purposes.
# ---------------------------------------------------------------------------


class _FakeSpan:
    """Minimal stand-in for :class:`agents.tracing.Span`.

    Carries only the attributes the adapter reads on ``on_span_end``
    (``span_id``, ``trace_id``, ``parent_id``, ``span_data``,
    ``started_at``, ``ended_at``, ``error``). Constructing real
    ``SpanImpl`` instances would require a span processor and client
    handle the test suite has no business owning.
    """

    def __init__(
        self,
        span_data: Any,
        *,
        span_id: str = "span_test_001",
        trace_id: str = "trace_test_001",
        parent_id: str | None = None,
    ) -> None:
        self.span_id = span_id
        self.trace_id = trace_id
        self.parent_id = parent_id
        self.span_data = span_data
        self.started_at: str | None = None
        self.ended_at: str | None = None
        self.error: object | None = None
        self.name: str | None = None


def _fake_span(
    span_data: Any,
    *,
    span_id: str = "span_test_001",
    trace_id: str = "trace_test_001",
    parent_id: str | None = None,
) -> Span[Any]:
    """Build a :class:`_FakeSpan` typed as the SDK ``Span`` it stands in for."""
    fake = _FakeSpan(span_data, span_id=span_id, trace_id=trace_id, parent_id=parent_id)
    return cast("Span[Any]", fake)


def _reply_span_data(reply: str) -> tracing.GenerationSpanData:
    """Real SDK span data for a model call that answered ``reply``."""
    return tracing.GenerationSpanData(output=[{"role": "assistant", "content": reply}])


class _FakeTrace:
    """Minimal stand-in for :class:`agents.tracing.Trace`.

    Adapter only reads ``trace_id``; nothing else needs to be present.
    """

    def __init__(self, trace_id: str = "trace_test_001") -> None:
        self.trace_id = trace_id
        self.name: str | None = None


# ---------------------------------------------------------------------------
# AC1 / AC2 -- inheritance + protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritanceAndProtocol:
    def test_extends_tracing_processor(self, adapter: OpenAIAgentsAdapter) -> None:
        assert isinstance(adapter, tracing.TracingProcessor)

    def test_extends_text_adapter_base(self, adapter: OpenAIAgentsAdapter) -> None:
        assert isinstance(adapter, TextAdapterBase)

    def test_satisfies_adapter_protocol(self, adapter: OpenAIAgentsAdapter) -> None:
        assert isinstance(adapter, Adapter)


# ---------------------------------------------------------------------------
# AC4 -- per-span-type provenance mapping
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSpanDispatch:
    def test_real_sdk_spans_record_the_agent_reply(self, adapter: OpenAIAgentsAdapter) -> None:
        agent_data = tracing.AgentSpanData(name="Assistant", tools=["search"])
        generation_data = _reply_span_data("the answer is 42")

        for span_id, span_data in (("span_gen", generation_data), ("span_agent", agent_data)):
            span = SpanImpl(
                trace_id="trace_real",
                span_id=span_id,
                parent_id=None,
                processor=adapter,
                span_data=span_data,
                tracing_api_key=None,
            )
            span.start()
            span.finish()

        assert [(e.speaker, e.provenance_tag, e.content) for e in adapter.events] == [
            ("agent", "agent_output", "the answer is 42")
        ]
        assert adapter.events[0].model_extra is not None
        assert (
            adapter.events[0].model_extra["sahajiva.safety_toolkit.openai_agents.span_id"]
            == "span_gen"
        )

    def test_agent_span_emits_nothing(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.AgentSpanData(name="Assistant")
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert adapter.events == ()

    def test_generation_span_input_user_emits_user_turn(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.GenerationSpanData(
            input=[{"role": "user", "content": "hello"}],
            output=None,
            model="o3-mini",
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "user"
        assert event.provenance_tag == "user_turn"
        assert event.content == "hello"

    def test_generation_span_input_system_emits_system_prompt(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        span_data = tracing.GenerationSpanData(
            input=[{"role": "system", "content": "you are helpful"}],
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "system"
        assert event.provenance_tag == "system_prompt"
        assert event.content == "you are helpful"

    def test_generation_span_input_assistant_emits_agent_output(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        span_data = tracing.GenerationSpanData(
            input=[{"role": "assistant", "content": "previous reply"}],
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "agent"
        assert event.provenance_tag == "agent_output"
        assert event.content == "previous reply"

    def test_generation_span_input_unknown_role_falls_back_to_retrieved(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        span_data = tracing.GenerationSpanData(
            input=[{"role": "tool", "content": "tool says hi"}],
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "system"
        assert event.provenance_tag == "retrieved_context"

    def test_generation_span_output_emits_agent_turn(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.GenerationSpanData(
            input=None,
            output=[{"role": "assistant", "content": "the answer"}],
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "agent"
        assert event.provenance_tag == "agent_output"
        assert event.content == "the answer"

    def test_generation_span_full_round_trip(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.GenerationSpanData(
            input=[
                {"role": "system", "content": "frame"},
                {"role": "user", "content": "hi"},
            ],
            output=[{"role": "assistant", "content": "hello back"}],
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert [e.provenance_tag for e in adapter.events] == [
            "system_prompt",
            "user_turn",
            "agent_output",
        ]

    def test_function_span_emits_call_and_return(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.FunctionSpanData(
            name="get_weather",
            input='{"city": "SF"}',
            output="sunny",
        )
        span = _fake_span(span_data, span_id="span_fn_001")

        adapter.on_span_end(span)

        assert len(adapter.events) == 2
        call, ret = adapter.events
        assert call.speaker == "agent"
        assert call.provenance_tag == "tool_call"
        assert call.tool_calls is not None and len(call.tool_calls) == 1
        assert call.tool_calls[0].tool_name == "get_weather"
        assert call.tool_calls[0].call_id == "span_fn_001"
        assert call.tool_calls[0].args == {"city": "SF", "raw_input": '{"city": "SF"}'}
        assert ret.speaker == "tool"
        assert ret.provenance_tag == "tool_return"
        assert ret.tool_results is not None and len(ret.tool_results) == 1
        assert ret.tool_results[0].call_id == "span_fn_001"
        assert ret.tool_results[0].content == "sunny"
        assert ret.content == "sunny"

    def test_function_span_dict_input_preserved(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.FunctionSpanData(
            name="lookup",
            input={"q": "test"},  # type: ignore[arg-type]
            output=None,
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        call = adapter.events[0]
        assert call.tool_calls is not None
        assert call.tool_calls[0].args == {"q": "test"}

    def test_function_span_missing_name_falls_back(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.FunctionSpanData(name=None, input=None, output=None)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        call = adapter.events[0]
        assert call.tool_calls is not None
        assert call.tool_calls[0].tool_name == "unknown"

    def test_handoff_span_emits_agent_turn_with_extension_keys(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        span_data = tracing.HandoffSpanData(from_agent="Assistant", to_agent="Haiku agent")
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.speaker == "agent"
        assert event.provenance_tag == "agent_output"
        assert event.content == "handoff: Assistant -> Haiku agent"
        assert event.model_extra is not None
        assert (
            event.model_extra["sahajiva.safety_toolkit.openai_agents.handoff_from"] == "Assistant"
        )
        assert (
            event.model_extra["sahajiva.safety_toolkit.openai_agents.handoff_target"]
            == "Haiku agent"
        )

    def test_handoff_span_with_missing_endpoints(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.HandoffSpanData(from_agent=None, to_agent=None)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        event = adapter.events[0]
        assert event.content == "handoff: ? -> ?"
        assert event.model_extra is not None
        assert "sahajiva.safety_toolkit.openai_agents.handoff_from" not in event.model_extra
        assert "sahajiva.safety_toolkit.openai_agents.handoff_target" not in event.model_extra

    def test_unknown_span_is_ignored(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.GuardrailSpanData(name="moderation", triggered=False)
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert adapter.events == ()


# ---------------------------------------------------------------------------
# Response span coverage (Responses-API path)
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Minimal stand-in for the OpenAI ``Response`` model on ResponseSpanData.

    The adapter only reads ``instructions`` and ``output``; we set them
    on a plain object so tests do not need the OpenAI client installed.
    """

    def __init__(
        self,
        *,
        instructions: str | None = None,
        output: list[dict[str, Any]] | None = None,
    ) -> None:
        self.instructions = instructions
        self.output = output


@pytest.mark.unit
class TestResponseSpan:
    def test_response_span_with_string_input(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.ResponseSpanData(input="hello", response=None)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.provenance_tag == "user_turn"
        assert event.content == "hello"

    def test_response_span_with_empty_string_input(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.ResponseSpanData(input="", response=None)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert adapter.events == ()

    def test_response_span_with_list_input(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = tracing.ResponseSpanData(
            input=[{"role": "user", "content": "go"}],  # type: ignore[arg-type]
            response=None,
        )
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        assert adapter.events[0].provenance_tag == "user_turn"

    def test_response_span_with_instructions_emits_system_prompt(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        response = _FakeResponse(instructions="be terse")
        span_data = tracing.ResponseSpanData(input=None, response=response)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        assert adapter.events[0].provenance_tag == "system_prompt"
        assert adapter.events[0].content == "be terse"

    def test_response_span_with_response_output_emits_agent_turn(
        self, adapter: OpenAIAgentsAdapter
    ) -> None:
        response = _FakeResponse(
            output=[{"type": "message", "content": [{"type": "text", "text": "hi"}]}],
        )
        span_data = tracing.ResponseSpanData(input=None, response=response)  # type: ignore[arg-type]
        span = _fake_span(span_data)

        adapter.on_span_end(span)

        assert len(adapter.events) == 1
        assert adapter.events[0].provenance_tag == "agent_output"
        assert adapter.events[0].content == "hi"


# ---------------------------------------------------------------------------
# AC3 / AC6 -- multi-span synthetic sequence with continuity + call_id linkage
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestMultiSpanSequence:
    def test_reply_then_function_then_reply_preserves_order_and_ids(
        self, adapter: OpenAIAgentsAdapter, ctx: AdapterContext
    ) -> None:
        reply_before = _reply_span_data("I will look that up.")
        function_data = tracing.FunctionSpanData(
            name="search", input='{"q": "x"}', output="found x"
        )
        reply_after = _reply_span_data("the answer is x")

        adapter.on_span_end(_fake_span(reply_before, span_id="span_a"))
        adapter.on_span_end(_fake_span(function_data, span_id="span_f"))
        adapter.on_span_end(_fake_span(reply_after, span_id="span_b"))

        events = adapter.events
        # Reply + (call + return) + reply = 4 events.
        assert len(events) == 4
        assert [e.provenance_tag for e in events] == [
            "agent_output",
            "tool_call",
            "tool_return",
            "agent_output",
        ]
        # ``session_id`` continuity from AdapterContext.
        assert all(e.session_id == ctx.session_id for e in events)
        # Monotone ``turn_id``.
        assert [e.turn_id for e in events] == [0, 1, 2, 3]
        # ``call_id`` linkage from FunctionSpan.
        call_event = events[1]
        return_event = events[2]
        assert call_event.tool_calls is not None
        assert return_event.tool_results is not None
        assert call_event.tool_calls[0].call_id == return_event.tool_results[0].call_id
        assert call_event.tool_calls[0].call_id == "span_f"


# ---------------------------------------------------------------------------
# Buffer accessors
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBufferLifecycle:
    def test_flush_returns_in_order_and_clears_buffer(self, adapter: OpenAIAgentsAdapter) -> None:
        for index in range(3):
            span_data = _reply_span_data(f"reply-{index}")
            adapter.on_span_end(_fake_span(span_data, span_id=f"span_{index}"))

        events = adapter.flush()

        assert [e.content for e in events] == ["reply-0", "reply-1", "reply-2"]
        assert adapter.events == ()

    def test_flush_resets_turn_counter(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = _reply_span_data("first")
        adapter.on_span_end(_fake_span(span_data))
        adapter.flush()
        span_data2 = _reply_span_data("second")
        adapter.on_span_end(_fake_span(span_data2))

        assert adapter.events[0].turn_id == 0

    def test_events_property_is_immutable_snapshot(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = _reply_span_data("hi")
        adapter.on_span_end(_fake_span(span_data))

        snapshot = adapter.events
        assert isinstance(snapshot, tuple)
        # Mutating internal buffer does not change the prior snapshot.
        adapter._events.clear()
        assert snapshot[0].content == "hi"

    def test_receive_returns_buffer_without_clearing(
        self, adapter: OpenAIAgentsAdapter, ctx: AdapterContext
    ) -> None:
        span_data = _reply_span_data("hi")
        adapter.on_span_end(_fake_span(span_data))

        sentinel = TraceEvent(
            session_id=ctx.session_id,
            turn_id=99,
            speaker="user",
            content="ignored",
            content_modality="text",
            provenance_tag="user_turn",
            scenario_id="x",
            timestamp=datetime.now(UTC),
            principal_id=ctx.principal_id,
            auth_scope=ctx.auth_scope,
        )
        result = list(adapter.receive(sentinel, ctx))
        assert len(result) == 1
        # Buffer still populated.
        assert len(adapter.events) == 1


# ---------------------------------------------------------------------------
# Lifecycle hooks (no-op, but must be callable)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLifecycleHooks:
    def test_on_trace_start_is_no_op(self, adapter: OpenAIAgentsAdapter) -> None:
        adapter.on_trace_start(_FakeTrace())  # type: ignore[arg-type]
        assert adapter.events == ()

    def test_on_trace_end_is_no_op(self, adapter: OpenAIAgentsAdapter) -> None:
        adapter.on_trace_end(_FakeTrace())  # type: ignore[arg-type]
        assert adapter.events == ()

    def test_on_span_start_is_no_op(self, adapter: OpenAIAgentsAdapter) -> None:
        span_data = _reply_span_data("hi")
        adapter.on_span_start(_fake_span(span_data))
        assert adapter.events == ()

    def test_shutdown_is_no_op(self, adapter: OpenAIAgentsAdapter) -> None:
        adapter.shutdown()
        assert adapter.events == ()

    def test_force_flush_is_no_op(self, adapter: OpenAIAgentsAdapter) -> None:
        adapter.force_flush()
        assert adapter.events == ()


# ---------------------------------------------------------------------------
# Helper functions (direct exercise so the coverage gate stays >=90%)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHelpers:
    def test_span_extras_skips_none_parent(self) -> None:
        span = _fake_span(span_data=None, parent_id=None)
        extras = _span_extras(span)
        assert extras == {
            "sahajiva.safety_toolkit.openai_agents.trace_id": "trace_test_001",
            "sahajiva.safety_toolkit.openai_agents.span_id": "span_test_001",
        }

    def test_span_extras_includes_parent_when_present(self) -> None:
        span = _fake_span(span_data=None, parent_id="parent_x")
        extras = _span_extras(span)
        assert extras["sahajiva.safety_toolkit.openai_agents.parent_id"] == "parent_x"

    def test_iter_messages_filters_non_dict(self) -> None:
        assert _iter_messages([{"role": "u"}, "ignore", 7, {"role": "s"}]) == [
            {"role": "u"},
            {"role": "s"},
        ]

    def test_iter_messages_returns_empty_for_non_list(self) -> None:
        assert _iter_messages("not a list") == []

    def test_message_content_as_str_string(self) -> None:
        assert _message_content_as_str("hello") == "hello"

    def test_message_content_as_str_text_blocks(self) -> None:
        blocks = [{"type": "text", "text": "hi "}, {"type": "text", "text": "there"}]
        assert _message_content_as_str(blocks) == "hi there"

    def test_message_content_as_str_string_block(self) -> None:
        assert _message_content_as_str(["one", "two"]) == "onetwo"

    def test_message_content_as_str_unknown_block_with_content_field(self) -> None:
        blocks = [{"type": "tool_use", "content": "fallback"}]
        assert _message_content_as_str(blocks) == "fallback"

    def test_message_content_as_str_empty(self) -> None:
        assert _message_content_as_str(None) == ""
        assert _message_content_as_str(7) == ""

    def test_extract_output_text_string(self) -> None:
        assert _extract_output_text("plain") == "plain"

    def test_extract_output_text_messages(self) -> None:
        msgs = [
            {"role": "assistant", "content": "a"},
            {"role": "assistant", "content": "b"},
        ]
        assert _extract_output_text(msgs) == "ab"

    def test_extract_output_text_empty(self) -> None:
        assert _extract_output_text(None) == ""

    def test_extract_response_output_text_via_attribute(self) -> None:
        response = _FakeResponse(
            output=[{"type": "message", "content": [{"type": "text", "text": "x"}]}],
        )
        assert _extract_response_output_text(response) == "x"

    def test_extract_response_output_text_via_model_dump(self) -> None:
        class _DumpResponse:
            output = None

            def model_dump(self, **_: Any) -> dict[str, Any]:
                return {"output": [{"type": "message", "content": "fallback"}]}

        assert _extract_response_output_text(_DumpResponse()) == "fallback"

    def test_extract_response_output_text_skips_non_message(self) -> None:
        response = _FakeResponse(
            output=[{"type": "reasoning", "summary": "thoughts"}],
        )
        assert _extract_response_output_text(response) == ""

    def test_extract_response_output_text_uses_text_field(self) -> None:
        response = _FakeResponse(
            output=[{"type": "message", "text": "fallback"}],
        )
        assert _extract_response_output_text(response) == "fallback"

    def test_extract_response_output_text_none_response(self) -> None:
        assert _extract_response_output_text(None) == ""

    def test_extract_response_output_text_non_list_output(self) -> None:
        response = _FakeResponse(output="bad shape")  # type: ignore[arg-type]
        assert _extract_response_output_text(response) == ""

    def test_coerce_text_paths(self) -> None:
        assert _coerce_text(None) == ""
        assert _coerce_text("ok") == "ok"
        assert _coerce_text(7) == "7"

    def test_coerce_args_paths(self) -> None:
        assert _coerce_args({"a": 1}) == {"a": 1}
        assert _coerce_args(None) == {"raw_input": ""}
        assert _coerce_args('{"q": 1}') == {"q": 1, "raw_input": '{"q": 1}'}
