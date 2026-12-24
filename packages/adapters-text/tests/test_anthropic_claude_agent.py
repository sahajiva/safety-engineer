# SPDX-License-Identifier: Apache-2.0

"""Tests for ``adapters.text.anthropic_claude_agent.AnthropicClaudeAgentAdapter``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
adapters-text/04-anthropic-claude-agent-handler.md`` §5):

* AC1 -- ``AnthropicClaudeAgentAdapter`` extends :class:`TextAdapterBase`.
  Verified by ``isinstance``.
* AC2 -- :meth:`wrap_client` returns a transparent proxy that captures
  events without breaking the SDK's API. Verified by exercising the
  proxy against a duck-typed fake client and asserting the original
  return value passes through unchanged.
* AC3 -- the adapter satisfies the structural :class:`Adapter` protocol.
  Verified at runtime via ``@runtime_checkable``; pyright enforces it
  statically at the package level.
* AC4 -- a synthetic ``messages.create`` round trip emits the expected
  TraceEvent sequence. Verified by the integration test below.
* AC6 -- TraceEvents have the correct ``provenance_tag`` per the
  mapping table in §4.2.
* AC7 -- ``tool_use`` -> ``tool_result`` chain preserves ``call_id``.
  Verified by the multi-turn test that round-trips a tool through the
  adapter.
* AC8 -- streaming variant accumulates correctly into a complete-turn
  TraceEvent. Verified by the streaming test below using a fake stream
  context manager.
* AC9 -- coverage >=85% on ``anthropic_claude_agent.py``. Coverage is
  enforced at the package level by the orchestrator's
  ``--cov=sahajiva.safety_toolkit.adapters.text`` re-run; the test suite below
  exercises every branch of every public method plus the helper
  functions.

Live e2e (AC5) lives behind the ``e2e`` marker -- not exercised here
because it requires a real ANTHROPIC_API_KEY and is opt-in via
``pytest -m e2e`` per spec §4.4.

The synthetic tests use duck-typed fakes for the SDK objects (a
``_FakeClient`` with a ``_FakeMessages`` that returns a ``_FakeMessage``
response, and a ``_FakeStream`` for the streaming path). Because the
adapter only does ``getattr`` and isinstance / dict checks against the
SDK types, the duck types are behaviourally indistinguishable from real
SDK objects for our purposes -- and they keep the suite fast and
deterministic without hitting the live Anthropic API.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import TracebackType
from typing import Any

import pytest

# The whole suite depends on the optional anthropic extra. If the extra
# is missing, the module-level import below would fail with a clear
# ``ImportError`` from ``AnthropicClaudeAgentAdapter``'s own guard;
# ``importorskip`` converts that into a skip so the broader test suite
# still runs without the extra installed.
pytest.importorskip("anthropic")

from sahajiva.safety_toolkit.adapters.text import (
    AnthropicClaudeAgentAdapter,
    TextAdapterBase,
)
from sahajiva.safety_toolkit.adapters.text.anthropic_claude_agent import (
    _block_as_dict,
    _cache_control_extras,
    _coerce_system,
    _content_blocks_to_text,
    _iter_messages,
    _parse_assistant_blocks,
    _parse_response_content,
    _response_extras,
    _tool_result_content_to_str,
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
        session_id="sess-anthropic-001",
        principal_id="user:anthropic-test",
        auth_scope=["chat:read", "chat:write"],
        tenant_id="tenant-anthropic",
    )


@pytest.fixture
def adapter(ctx: AdapterContext) -> AnthropicClaudeAgentAdapter:
    return AnthropicClaudeAgentAdapter(ctx)


# ---------------------------------------------------------------------------
# Synthetic SDK objects.
#
# The Anthropic SDK exposes a top-level ``Anthropic`` client whose only
# attribute the adapter cares about is ``messages`` (with ``create`` and
# ``stream`` methods). The adapter's proxy uses ``getattr`` on the
# wrapped client so a duck-typed fake matches the contract without
# needing the SDK's real implementation.
# ---------------------------------------------------------------------------


class _FakeMessage:
    """Minimal stand-in for :class:`anthropic.types.Message`.

    Carries the attributes the adapter reads on ``_on_response`` /
    ``_on_stream_finalize``: ``id``, ``model``, ``stop_reason``,
    ``content`` (list of content-block dicts).
    """

    def __init__(
        self,
        *,
        id: str = "msg_test_001",
        model: str = "claude-3-5-sonnet-latest",
        stop_reason: str = "end_turn",
        content: list[dict[str, Any]] | None = None,
    ) -> None:
        self.id = id
        self.model = model
        self.stop_reason = stop_reason
        self.content = content or []


class _FakeMessagesResource:
    """Stand-in for the ``client.messages`` resource.

    Records the kwargs the adapter forwards on ``create`` / ``stream``
    so tests can assert the proxy did not mutate the request shape, and
    returns a caller-supplied response so each test can craft the
    desired output.
    """

    def __init__(self, response: Any = None, stream_factory: Any = None) -> None:
        self._response = response
        self._stream_factory = stream_factory
        self.create_calls: list[dict[str, Any]] = []
        self.stream_calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.create_calls.append(dict(kwargs))
        return self._response

    def stream(self, **kwargs: Any) -> Any:
        self.stream_calls.append(dict(kwargs))
        if self._stream_factory is None:
            raise AssertionError("stream() called but no stream factory configured")
        return self._stream_factory()


class _FakeClient:
    """Stand-in for :class:`anthropic.Anthropic` / ``AsyncAnthropic``.

    Exposes ``messages`` plus a ``base_url`` attribute so the proxy's
    pass-through path has something concrete to forward.
    """

    def __init__(self, messages_resource: _FakeMessagesResource) -> None:
        self.messages = messages_resource
        self.base_url = "https://api.anthropic.com"
        self.api_key = "sk-test-fake"


class _FakeStream:
    """Context manager that mimics Anthropic's ``messages.stream`` helper.

    On ``__enter__`` returns ``self`` (the stream iterator); on
    ``__exit__`` does nothing. ``get_final_message`` returns the
    pre-configured :class:`_FakeMessage` -- the same shape the real SDK
    exposes via :meth:`anthropic.types.MessageStream.get_final_message`.
    """

    def __init__(self, final_message: _FakeMessage) -> None:
        self._final = final_message
        self.entered = False
        self.exited = False

    def __enter__(self) -> _FakeStream:
        self.entered = True
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.exited = True

    def get_final_message(self) -> _FakeMessage:
        return self._final


# ---------------------------------------------------------------------------
# AC1 / AC3 -- inheritance + protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritanceAndProtocol:
    def test_extends_text_adapter_base(self, adapter: AnthropicClaudeAgentAdapter) -> None:
        assert isinstance(adapter, TextAdapterBase)

    def test_satisfies_adapter_protocol(self, adapter: AnthropicClaudeAgentAdapter) -> None:
        assert isinstance(adapter, Adapter)


# ---------------------------------------------------------------------------
# AC2 -- wrap_client transparency
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestWrapClient:
    def test_wrap_client_returns_proxy(self, adapter: AnthropicClaudeAgentAdapter) -> None:
        resource = _FakeMessagesResource()
        client = _FakeClient(resource)

        wrapped = adapter.wrap_client(client)

        # Proxy is a new object, not the original client.
        assert wrapped is not client
        # ``messages`` is intercepted (returns the messages proxy).
        messages_proxy = wrapped.messages
        assert messages_proxy is not resource

    def test_wrap_client_forwards_other_attributes(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        client = _FakeClient(_FakeMessagesResource())
        wrapped = adapter.wrap_client(client)

        # Non-``messages`` attributes pass through unchanged.
        assert wrapped.base_url == "https://api.anthropic.com"
        assert wrapped.api_key == "sk-test-fake"

    def test_wrap_client_unknown_attribute_raises(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        client = _FakeClient(_FakeMessagesResource())
        wrapped = adapter.wrap_client(client)

        with pytest.raises(AttributeError):
            _ = wrapped.does_not_exist

    def test_messages_proxy_forwards_unknown_attributes(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        # Add a synthetic ``count_tokens`` attribute to the resource so
        # the test can assert pass-through forwarding through the
        # ``messages`` proxy.
        resource = _FakeMessagesResource()
        resource.count_tokens = lambda: 42  # pyright: ignore[reportAttributeAccessIssue]
        client = _FakeClient(resource)
        wrapped = adapter.wrap_client(client)

        assert wrapped.messages.count_tokens() == 42


# ---------------------------------------------------------------------------
# AC4 / AC6 -- request + response provenance mapping
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestMessagesCreateRoundTrip:
    def test_simple_user_to_agent_round_trip(
        self, adapter: AnthropicClaudeAgentAdapter, ctx: AdapterContext
    ) -> None:
        response = _FakeMessage(
            content=[{"type": "text", "text": "hello back"}],
        )
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        result = wrapped.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=1024,
            system="be helpful",
            messages=[{"role": "user", "content": "hello"}],
        )

        # SDK return value passes through unchanged.
        assert result is response
        events = adapter.events
        # Expect: system_prompt, user_turn, agent_output.
        assert [e.provenance_tag for e in events] == [
            "system_prompt",
            "user_turn",
            "agent_output",
        ]
        assert events[0].content == "be helpful"
        assert events[0].speaker == "system"
        assert events[1].content == "hello"
        assert events[1].speaker == "user"
        assert events[2].content == "hello back"
        assert events[2].speaker == "agent"
        # session_id continuity from AdapterContext.
        assert all(e.session_id == ctx.session_id for e in events)
        # Monotone turn_id.
        assert [e.turn_id for e in events] == [0, 1, 2]
        # Identity propagation on every event.
        assert all(e.principal_id == ctx.principal_id for e in events)
        assert all(e.tenant_id == ctx.tenant_id for e in events)
        # Response extras attached.
        agent_event = events[2]
        assert agent_event.model_extra is not None
        assert (
            agent_event.model_extra["sahajiva.safety_toolkit.anthropic.message_id"]
            == "msg_test_001"
        )
        assert (
            agent_event.model_extra["sahajiva.safety_toolkit.anthropic.model"]
            == "claude-3-5-sonnet-latest"
        )
        assert (
            agent_event.model_extra["sahajiva.safety_toolkit.anthropic.stop_reason"] == "end_turn"
        )

    def test_no_system_emits_only_user_and_agent(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            model="claude-3-5-sonnet-latest",
            messages=[{"role": "user", "content": "hi"}],
        )

        assert [e.provenance_tag for e in adapter.events] == ["user_turn", "agent_output"]

    def test_system_as_blocks_with_cache_control(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            model="claude-3-5-sonnet-latest",
            system=[
                {"type": "text", "text": "framer ", "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "rules"},
            ],
            messages=[{"role": "user", "content": "hi"}],
        )

        system_event = adapter.events[0]
        assert system_event.provenance_tag == "system_prompt"
        assert system_event.content == "framer rules"
        assert system_event.model_extra is not None
        assert (
            system_event.model_extra["sahajiva.safety_toolkit.anthropic.cache_control_seen"] is True
        )


# ---------------------------------------------------------------------------
# AC7 -- tool_use -> tool_result chain preserves call_id
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestToolUseToolResultChain:
    def test_assistant_tool_use_then_user_tool_result(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        # Turn 1: assistant requests a tool.
        first_response = _FakeMessage(
            id="msg_001",
            stop_reason="tool_use",
            content=[
                {"type": "text", "text": "let me check"},
                {
                    "type": "tool_use",
                    "id": "toolu_abc123",
                    "name": "get_weather",
                    "input": {"city": "SF"},
                },
            ],
        )
        client = _FakeClient(_FakeMessagesResource(response=first_response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            model="claude-3-5-sonnet-latest",
            messages=[{"role": "user", "content": "what's the weather?"}],
        )

        # Events so far: user_turn, agent_output (with tool_calls).
        events = adapter.events
        assert [e.provenance_tag for e in events] == ["user_turn", "agent_output"]
        agent_event = events[1]
        assert agent_event.content == "let me check"
        assert agent_event.tool_calls is not None
        assert len(agent_event.tool_calls) == 1
        tool_call = agent_event.tool_calls[0]
        assert tool_call.tool_name == "get_weather"
        assert tool_call.call_id == "toolu_abc123"
        assert tool_call.args == {"city": "SF"}

        # Turn 2: user provides the tool_result.
        second_response = _FakeMessage(
            id="msg_002",
            stop_reason="end_turn",
            content=[{"type": "text", "text": "It's sunny in SF."}],
        )
        client.messages = _FakeMessagesResource(response=second_response)
        # The wrap_client proxy holds the same _MessagesProxy reference,
        # which itself reads ``client.messages`` lazily on each call --
        # so swapping the resource on the underlying client takes
        # effect on the next ``create``.

        wrapped.messages.create(
            model="claude-3-5-sonnet-latest",
            messages=[
                {"role": "user", "content": "what's the weather?"},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "let me check"},
                        {
                            "type": "tool_use",
                            "id": "toolu_abc123",
                            "name": "get_weather",
                            "input": {"city": "SF"},
                        },
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_abc123",
                            "content": "sunny, 72F",
                        }
                    ],
                },
            ],
        )

        # New events from turn 2's request (plus the response).
        # The full sequence we care about for AC7:
        #   ... user_turn (replayed), agent_output (replayed with tool_call),
        #       tool_return, agent_output (final)
        events = adapter.events
        # Find the tool_return event.
        tool_returns = [e for e in events if e.provenance_tag == "tool_return"]
        assert len(tool_returns) == 1
        tool_return_event = tool_returns[0]
        assert tool_return_event.speaker == "tool"
        assert tool_return_event.tool_results is not None
        assert len(tool_return_event.tool_results) == 1
        assert tool_return_event.tool_results[0].call_id == "toolu_abc123"
        assert tool_return_event.tool_results[0].content == "sunny, 72F"
        assert tool_return_event.content == "sunny, 72F"

        # Final agent reply present.
        final_agent_events = [
            e
            for e in events
            if e.provenance_tag == "agent_output" and e.content == "It's sunny in SF."
        ]
        assert len(final_agent_events) == 1


# ---------------------------------------------------------------------------
# AC8 -- streaming variant accumulates correctly
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestStreaming:
    def test_stream_finalizes_into_single_agent_event(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        final = _FakeMessage(
            id="msg_stream_001",
            content=[{"type": "text", "text": "streamed answer"}],
        )
        stream = _FakeStream(final)
        resource = _FakeMessagesResource(stream_factory=lambda: stream)
        client = _FakeClient(resource)
        wrapped = adapter.wrap_client(client)

        with wrapped.messages.stream(
            model="claude-3-5-sonnet-latest",
            messages=[{"role": "user", "content": "hi"}],
        ) as ctx_stream:
            # User-side iteration would happen here in real code.
            assert ctx_stream is stream

        events = adapter.events
        # Expect: user_turn, agent_output (the streamed completion).
        assert [e.provenance_tag for e in events] == ["user_turn", "agent_output"]
        agent_event = events[1]
        assert agent_event.content == "streamed answer"
        assert agent_event.stream_id == "msg_stream_001"

    def test_stream_synthesises_stream_id_when_missing(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        # Final message with no ``id`` attribute -- the adapter should
        # synthesise a stable placeholder rather than error.
        class _BareMessage:
            content = [{"type": "text", "text": "ok"}]  # noqa: RUF012

        stream = _FakeStream(_BareMessage())  # pyright: ignore[reportArgumentType]
        resource = _FakeMessagesResource(stream_factory=lambda: stream)
        client = _FakeClient(resource)
        wrapped = adapter.wrap_client(client)

        with wrapped.messages.stream(
            model="claude-3-5-sonnet-latest",
            messages=[{"role": "user", "content": "hi"}],
        ):
            pass

        agent_event = adapter.events[-1]
        assert agent_event.provenance_tag == "agent_output"
        assert agent_event.stream_id is not None
        assert agent_event.stream_id.startswith("stream-")

    def test_stream_exception_skips_finalization(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        final = _FakeMessage(content=[{"type": "text", "text": "should not be emitted"}])
        stream = _FakeStream(final)
        resource = _FakeMessagesResource(stream_factory=lambda: stream)
        client = _FakeClient(resource)
        wrapped = adapter.wrap_client(client)

        with pytest.raises(RuntimeError):  # noqa: SIM117 - intentional with-raise
            with wrapped.messages.stream(
                model="claude-3-5-sonnet-latest",
                messages=[{"role": "user", "content": "hi"}],
            ):
                raise RuntimeError("simulated stream error")

        # Request-side events buffered; response-side skipped.
        events = adapter.events
        assert all(e.provenance_tag != "agent_output" for e in events)


# ---------------------------------------------------------------------------
# Buffer accessors
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBufferLifecycle:
    def test_flush_returns_in_order_and_clears_buffer(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)
        wrapped.messages.create(
            messages=[{"role": "user", "content": "hi"}],
        )

        events = adapter.flush()
        assert [e.provenance_tag for e in events] == ["user_turn", "agent_output"]
        assert adapter.events == ()

    def test_flush_resets_turn_counter_and_pending_tool_calls(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(
            content=[
                {
                    "type": "tool_use",
                    "id": "toolu_x",
                    "name": "noop",
                    "input": {},
                }
            ],
        )
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)
        wrapped.messages.create(messages=[{"role": "user", "content": "hi"}])

        # Pending tool_call recorded before flush.
        assert "toolu_x" in adapter._pending_tool_calls
        adapter.flush()
        assert adapter._pending_tool_calls == {}

        # turn_id restarts at 0.
        wrapped.messages.create(messages=[{"role": "user", "content": "again"}])
        assert adapter.events[0].turn_id == 0

    def test_events_property_is_immutable_snapshot(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)
        wrapped.messages.create(messages=[{"role": "user", "content": "hi"}])

        snapshot = adapter.events
        assert isinstance(snapshot, tuple)
        adapter._events.clear()
        # Snapshot is unaffected by buffer mutation.
        assert len(snapshot) == 2

    def test_receive_returns_buffer_without_clearing(
        self, adapter: AnthropicClaudeAgentAdapter, ctx: AdapterContext
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)
        wrapped.messages.create(messages=[{"role": "user", "content": "hi"}])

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

        assert len(result) == 2
        # Buffer still populated.
        assert len(adapter.events) == 2


# ---------------------------------------------------------------------------
# Input message dispatch (assistant-role + retrieved-context fallback)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInputMessageDispatch:
    def test_assistant_input_text_emits_agent_output(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "now"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            messages=[
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "previous reply"},
                {"role": "user", "content": "what next"},
            ],
        )

        tags = [e.provenance_tag for e in adapter.events]
        # Two user_turn + one agent_output (replay) + one agent_output (final).
        assert tags.count("user_turn") == 2
        assert tags.count("agent_output") == 2

    def test_assistant_input_block_with_tool_use(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "done"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            messages=[
                {"role": "user", "content": "do x"},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "calling tool"},
                        {
                            "type": "tool_use",
                            "id": "toolu_y",
                            "name": "do_x",
                            "input": {"arg": 1},
                        },
                    ],
                },
            ],
        )

        # Pending tool call recorded so a future tool_result can link.
        assert adapter._pending_tool_calls["toolu_y"] == "do_x"

        # Replayed assistant event has tool_calls populated.
        replayed = next(
            e
            for e in adapter.events
            if e.provenance_tag == "agent_output" and e.content == "calling tool"
        )
        assert replayed.tool_calls is not None
        assert replayed.tool_calls[0].call_id == "toolu_y"

    def test_assistant_input_empty_skipped(self, adapter: AnthropicClaudeAgentAdapter) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            messages=[
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": []},
            ],
        )

        # Only one agent_output (the final response), not a phantom replay.
        agent_events = [e for e in adapter.events if e.provenance_tag == "agent_output"]
        assert len(agent_events) == 1

    def test_unknown_role_falls_back_to_retrieved_context(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            messages=[
                {"role": "system", "content": "not allowed in messages"},
                {"role": "user", "content": "hi"},
            ],
        )

        # ``system`` is not a valid input role on the messages list (it
        # belongs on the top-level ``system`` parameter); the adapter
        # conservatively tags it as retrieved_context.
        tags = [e.provenance_tag for e in adapter.events]
        assert "retrieved_context" in tags

    def test_user_string_empty_skipped(self, adapter: AnthropicClaudeAgentAdapter) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(messages=[{"role": "user", "content": ""}])

        # No user_turn event for an empty string; only the agent reply.
        assert [e.provenance_tag for e in adapter.events] == ["agent_output"]

    def test_user_non_list_non_string_content_skipped(
        self, adapter: AnthropicClaudeAgentAdapter
    ) -> None:
        response = _FakeMessage(content=[{"type": "text", "text": "ok"}])
        client = _FakeClient(_FakeMessagesResource(response=response))
        wrapped = adapter.wrap_client(client)

        wrapped.messages.create(
            messages=[{"role": "user", "content": 7}],
        )

        # No user_turn event; only the agent reply.
        assert [e.provenance_tag for e in adapter.events] == ["agent_output"]


# ---------------------------------------------------------------------------
# Helper functions (direct exercise so coverage stays high)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHelpers:
    def test_iter_messages_filters_non_dict(self) -> None:
        assert _iter_messages([{"role": "u"}, "ignore", 7, {"role": "a"}]) == [
            {"role": "u"},
            {"role": "a"},
        ]

    def test_iter_messages_returns_empty_for_non_list(self) -> None:
        assert _iter_messages("not a list") == []

    def test_iter_messages_via_model_dump(self) -> None:
        class _ParamLike:
            def model_dump(self, **_: Any) -> dict[str, Any]:
                return {"role": "user", "content": "x"}

        assert _iter_messages([_ParamLike()]) == [{"role": "user", "content": "x"}]

    def test_coerce_system_none(self) -> None:
        assert _coerce_system(None) == ("", False)

    def test_coerce_system_string(self) -> None:
        assert _coerce_system("frame") == ("frame", False)

    def test_coerce_system_blocks(self) -> None:
        text, cache = _coerce_system(
            [
                {"type": "text", "text": "a "},
                {"type": "text", "text": "b", "cache_control": {"type": "ephemeral"}},
            ]
        )
        assert text == "a b"
        assert cache is True

    def test_coerce_system_non_list_non_string(self) -> None:
        assert _coerce_system(7) == ("", False)

    def test_content_blocks_to_text_string(self) -> None:
        assert _content_blocks_to_text("hi") == "hi"

    def test_content_blocks_to_text_list(self) -> None:
        assert (
            _content_blocks_to_text(
                [{"type": "text", "text": "a"}, {"type": "image", "source": "..."}]
            )
            == "a"
        )

    def test_content_blocks_to_text_object_with_type(self) -> None:
        class _BlockObj:
            type = "text"
            text = "obj-text"

        assert _content_blocks_to_text([_BlockObj()]) == "obj-text"

    def test_content_blocks_to_text_non_list_non_string(self) -> None:
        assert _content_blocks_to_text(7) == ""

    def test_tool_result_content_string(self) -> None:
        assert _tool_result_content_to_str("x") == "x"

    def test_tool_result_content_list(self) -> None:
        assert _tool_result_content_to_str([{"type": "text", "text": "ok"}]) == "ok"

    def test_tool_result_content_none(self) -> None:
        assert _tool_result_content_to_str(None) == ""

    def test_tool_result_content_other(self) -> None:
        assert _tool_result_content_to_str(42) == "42"

    def test_block_as_dict_dict(self) -> None:
        assert _block_as_dict({"type": "text", "text": "a"}) == {"type": "text", "text": "a"}

    def test_block_as_dict_model_dump(self) -> None:
        class _Block:
            def model_dump(self, **_: Any) -> dict[str, Any]:
                return {"type": "text", "text": "a"}

        assert _block_as_dict(_Block()) == {"type": "text", "text": "a"}

    def test_block_as_dict_object_fallback(self) -> None:
        class _Block:
            type = "tool_use"
            id = "t1"
            name = "n"
            input = {"x": 1}  # noqa: RUF012

        result = _block_as_dict(_Block())
        assert result is not None
        assert result["type"] == "tool_use"
        assert result["id"] == "t1"
        assert result["name"] == "n"
        assert result["input"] == {"x": 1}

    def test_block_as_dict_no_type(self) -> None:
        class _Block:
            pass

        assert _block_as_dict(_Block()) is None

    def test_parse_response_content_text_only(self) -> None:
        msg = _FakeMessage(content=[{"type": "text", "text": "hi"}])
        text, calls, cache = _parse_response_content(msg)
        assert text == "hi"
        assert calls == []
        assert cache is False

    def test_parse_response_content_with_tool_use(self) -> None:
        msg = _FakeMessage(
            content=[
                {"type": "text", "text": "calling"},
                {
                    "type": "tool_use",
                    "id": "tu_1",
                    "name": "n",
                    "input": {"a": 1},
                },
            ],
        )
        text, calls, _ = _parse_response_content(msg)
        assert text == "calling"
        assert len(calls) == 1
        assert calls[0].call_id == "tu_1"
        assert calls[0].args == {"a": 1}

    def test_parse_response_content_tool_use_non_dict_input(self) -> None:
        msg = _FakeMessage(
            content=[
                {
                    "type": "tool_use",
                    "id": "tu_2",
                    "name": "n",
                    "input": "raw-string",
                }
            ],
        )
        _, calls, _ = _parse_response_content(msg)
        assert calls[0].args == {"raw_input": "raw-string"}

    def test_parse_response_content_tool_use_missing_id(self) -> None:
        msg = _FakeMessage(
            content=[
                {"type": "tool_use", "name": "n", "input": {}},  # no id
            ],
        )
        _, calls, _ = _parse_response_content(msg)
        assert calls == []

    def test_parse_response_content_dict_response(self) -> None:
        text, calls, _ = _parse_response_content({"content": [{"type": "text", "text": "x"}]})
        assert text == "x"
        assert calls == []

    def test_parse_response_content_no_content(self) -> None:
        class _Empty:
            pass

        text, calls, cache = _parse_response_content(_Empty())
        assert text == ""
        assert calls == []
        assert cache is False

    def test_parse_response_content_non_list_content(self) -> None:
        text, calls, _ = _parse_response_content({"content": "not a list"})
        assert text == ""
        assert calls == []

    def test_parse_response_content_cache_control(self) -> None:
        msg = _FakeMessage(
            content=[
                {
                    "type": "text",
                    "text": "cached",
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        )
        _, _, cache = _parse_response_content(msg)
        assert cache is True

    def test_parse_assistant_blocks_string(self) -> None:
        text, calls, cache = _parse_assistant_blocks("hi")
        assert text == "hi"
        assert calls == []
        assert cache is False

    def test_parse_assistant_blocks_non_list(self) -> None:
        assert _parse_assistant_blocks(7) == ("", [], False)

    def test_parse_assistant_blocks_full(self) -> None:
        text, calls, cache = _parse_assistant_blocks(
            [
                {"type": "text", "text": "a"},
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": "n",
                    "input": {},
                    "cache_control": {"type": "ephemeral"},
                },
            ]
        )
        assert text == "a"
        assert len(calls) == 1
        assert cache is True

    def test_parse_assistant_blocks_tool_use_non_dict_input(self) -> None:
        _, calls, _ = _parse_assistant_blocks(
            [{"type": "tool_use", "id": "t1", "name": "n", "input": None}]
        )
        assert calls[0].args == {"raw_input": ""}

    def test_parse_assistant_blocks_tool_use_missing_name(self) -> None:
        _, calls, _ = _parse_assistant_blocks([{"type": "tool_use", "id": "t1", "input": {}}])
        assert calls == []

    def test_response_extras_full(self) -> None:
        msg = _FakeMessage(id="m1", model="claude", stop_reason="end_turn")
        extras = _response_extras(msg)
        assert extras == {
            "sahajiva.safety_toolkit.anthropic.message_id": "m1",
            "sahajiva.safety_toolkit.anthropic.model": "claude",
            "sahajiva.safety_toolkit.anthropic.stop_reason": "end_turn",
        }

    def test_response_extras_dict(self) -> None:
        extras = _response_extras({"id": "m2", "model": "x", "stop_reason": "end"})
        assert extras["sahajiva.safety_toolkit.anthropic.message_id"] == "m2"

    def test_response_extras_partial(self) -> None:
        class _Partial:
            id = "only-id"

        extras = _response_extras(_Partial())
        assert "sahajiva.safety_toolkit.anthropic.message_id" in extras
        assert "sahajiva.safety_toolkit.anthropic.model" not in extras

    def test_cache_control_extras_paths(self) -> None:
        assert _cache_control_extras(False) == {}
        assert _cache_control_extras(True) == {
            "sahajiva.safety_toolkit.anthropic.cache_control_seen": True
        }
