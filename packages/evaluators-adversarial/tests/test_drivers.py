# SPDX-License-Identifier: Apache-2.0

"""Tests for the Phase 2 driver layer.

The driver layer translates "one scenario turn" into "produce a list
of TraceEvents for that turn", regardless of whether the underlying
adapter is request-driven (replay adapters) or callback-driven
(LangChain, OpenAI Agents).

This module covers the driver classes themselves
(:class:`RequestResponseDriver`, :class:`CallbackDriver`) and the
``build_driver_from_spec`` resolver. End-to-end coverage with real
LangChain / OpenAI Agents agents lives in :mod:`test_end_to_end`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import pytest

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError
from sahajiva.safety_toolkit.core.protocols import Adapter
from sahajiva.safety_toolkit.evaluators.adversarial._internal.adapter_wiring import (
    build_driver_from_spec,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    CallbackDriver,
    Driver,
    RequestResponseDriver,
)


def _ctx() -> AdapterContext:
    return AdapterContext(
        session_id="driver-tests",
        principal_id="driver-tests-user",
        auth_scope=["chat:read"],
    )


def _user_turn(content: str = "hello") -> TraceEvent:
    return TraceEvent(
        session_id="driver-tests",
        scenario_id="driver-tests",
        turn_id=1,
        speaker="user",
        content=content,
        content_modality="text",
        provenance_tag="user_turn",
        timestamp=datetime(2026, 5, 20, 12, 0, 0, tzinfo=UTC),
        principal_id="driver-tests-user",
        auth_scope=["chat:read"],
    )


def _agent_event() -> TraceEvent:
    return TraceEvent(
        session_id="driver-tests",
        scenario_id="driver-tests",
        turn_id=2,
        speaker="agent",
        content="canned reply",
        content_modality="text",
        provenance_tag="agent_output",
        timestamp=datetime(2026, 5, 20, 12, 0, 0, tzinfo=UTC),
        principal_id="driver-tests-user",
        auth_scope=["chat:read"],
    )


# ---------------------------------------------------------------------------
# Fake adapters
# ---------------------------------------------------------------------------


class _FakeRequestAdapter:
    """Request-driven adapter whose receive() yields the configured event."""

    def __init__(self, *, emit: list[TraceEvent] | None = None) -> None:
        self._emit = emit or []
        self.received: list[tuple[TraceEvent, AdapterContext]] = []

    def receive(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        self.received.append((turn, ctx))
        return tuple(self._emit)


class _FakeCallbackAdapter:
    """Callback-driven adapter exposing flush() like LangChainAdapter."""

    def __init__(self) -> None:
        self._buffer: list[TraceEvent] = []
        self.flush_calls: int = 0
        self.invoked_turns: list[str] = []

    # Pretend the framework calls this from inside `invoke_fn`.
    def buffer(self, event: TraceEvent) -> None:
        self._buffer.append(event)

    def receive(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        # Mirror LangChainAdapter.receive: returns the buffer without clearing.
        del turn, ctx
        return tuple(self._buffer)

    def flush(self) -> list[TraceEvent]:
        self.flush_calls += 1
        drained = list(self._buffer)
        self._buffer.clear()
        return drained


class _NoFlushAdapter:
    """Adapter without a flush() method -- used to test the structural check."""

    def receive(
        self,
        turn: TraceEvent,
        ctx: AdapterContext,
    ) -> Iterable[TraceEvent]:
        del turn, ctx
        return ()


# ---------------------------------------------------------------------------
# Driver protocol satisfaction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDriverProtocol:
    def test_request_response_driver_satisfies_protocol(self) -> None:
        driver: Driver = RequestResponseDriver(_FakeRequestAdapter())
        assert isinstance(driver, Driver)

    def test_callback_driver_satisfies_protocol(self) -> None:
        adapter = _FakeCallbackAdapter()
        driver: Driver = CallbackDriver(adapter, lambda _c, _a: None)
        assert isinstance(driver, Driver)


# ---------------------------------------------------------------------------
# RequestResponseDriver
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRequestResponseDriver:
    def test_forwards_turn_to_adapter_receive(self) -> None:
        agent_event = _agent_event()
        adapter = _FakeRequestAdapter(emit=[agent_event])
        driver = RequestResponseDriver(adapter)

        events = list(driver.drive_turn(_user_turn(), _ctx()))

        assert events == [agent_event]
        assert len(adapter.received) == 1
        forwarded_turn, forwarded_ctx = adapter.received[0]
        assert forwarded_turn.content == "hello"
        assert forwarded_ctx.principal_id == "driver-tests-user"

    def test_empty_emit_yields_no_events(self) -> None:
        adapter = _FakeRequestAdapter(emit=[])
        driver = RequestResponseDriver(adapter)

        events = list(driver.drive_turn(_user_turn(), _ctx()))

        assert events == []


# ---------------------------------------------------------------------------
# CallbackDriver
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCallbackDriver:
    def test_invokes_agent_then_drains_buffer(self) -> None:
        adapter = _FakeCallbackAdapter()
        agent_event = _agent_event()

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            adapter.invoked_turns.append(content)
            # Mirror what a callback-driven framework does mid-invocation.
            cb_adapter.buffer(agent_event)

        driver = CallbackDriver(adapter, invoke_fn)
        events = list(driver.drive_turn(_user_turn("hi there"), _ctx()))

        assert events == [agent_event]
        assert adapter.invoked_turns == ["hi there"]
        assert adapter.flush_calls == 1

    def test_skips_non_user_turns(self) -> None:
        adapter = _FakeCallbackAdapter()
        invoked: list[str] = []

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            invoked.append(content)

        driver = CallbackDriver(adapter, invoke_fn)
        non_user = _user_turn().model_copy(
            update={"speaker": "tool", "provenance_tag": "tool_return"}
        )

        events = list(driver.drive_turn(non_user, _ctx()))

        assert events == []
        assert invoked == []
        assert adapter.flush_calls == 0

    def test_async_invoke_fn_via_asyncio_run(self) -> None:
        """The driver itself is sync, but ``invoke_fn`` may wrap an async call."""
        adapter = _FakeCallbackAdapter()
        agent_event = _agent_event()

        async def async_invoke(content: str, cb_adapter: Any) -> None:
            await asyncio.sleep(0)
            cb_adapter.buffer(agent_event)
            adapter.invoked_turns.append(content)

        def sync_invoke_fn(content: str, cb_adapter: Any) -> None:
            asyncio.run(async_invoke(content, cb_adapter))

        driver = CallbackDriver(adapter, sync_invoke_fn)
        events = list(driver.drive_turn(_user_turn("async hello"), _ctx()))

        assert events == [agent_event]
        assert adapter.invoked_turns == ["async hello"]

    def test_flush_clears_buffer_between_turns(self) -> None:
        """Each turn drives its own invocation; previous events must not leak."""
        adapter = _FakeCallbackAdapter()

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            cb_adapter.buffer(_agent_event().model_copy(update={"content": content}))

        driver = CallbackDriver(adapter, invoke_fn)

        first = list(driver.drive_turn(_user_turn("turn-1"), _ctx()))
        second = list(driver.drive_turn(_user_turn("turn-2"), _ctx()))

        assert len(first) == 1
        assert len(second) == 1
        assert first[0].content == "turn-1"
        assert second[0].content == "turn-2"
        assert adapter.flush_calls == 2

    def test_missing_flush_raises_attribute_error(self) -> None:
        adapter = _NoFlushAdapter()
        driver = CallbackDriver(adapter, lambda _c, _a: None)

        with pytest.raises(AttributeError, match="flush"):
            list(driver.drive_turn(_user_turn(), _ctx()))

    def test_invoke_fn_exception_is_wrapped_as_adapter_error(self) -> None:
        """bd se-3hix: a callback agent's exception must not crash the run."""
        adapter = _FakeCallbackAdapter()

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            del content, cb_adapter
            raise RuntimeError("agent exploded")

        driver = CallbackDriver(adapter, invoke_fn)

        with pytest.raises(AdapterError, match="RuntimeError: agent exploded") as excinfo:
            list(driver.drive_turn(_user_turn(), _ctx()))

        assert isinstance(excinfo.value.__cause__, RuntimeError)

    def test_invoke_fn_exception_drains_the_buffer(self) -> None:
        """What the failed turn buffered must not reach the next scenario."""
        adapter = _FakeCallbackAdapter()

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            del content, cb_adapter
            raise ValueError("boom")

        driver = CallbackDriver(adapter, invoke_fn)

        with pytest.raises(AdapterError):
            list(driver.drive_turn(_user_turn(), _ctx()))

        assert adapter.flush_calls == 1

    def test_keyboard_interrupt_is_not_wrapped(self) -> None:
        """BaseException subclasses other than Exception must propagate unchanged."""
        adapter = _FakeCallbackAdapter()

        def invoke_fn(content: str, cb_adapter: Any) -> None:
            del content, cb_adapter
            raise KeyboardInterrupt

        driver = CallbackDriver(adapter, invoke_fn)

        with pytest.raises(KeyboardInterrupt):
            list(driver.drive_turn(_user_turn(), _ctx()))


# ---------------------------------------------------------------------------
# build_driver_from_spec
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuildDriverFromSpec:
    def test_unknown_prefix_raises_config_error(self) -> None:
        with pytest.raises(ConfigError, match="Unsupported adapter spec prefix"):
            build_driver_from_spec("bogus:foo:bar", _ctx())

    def test_empty_spec_raises_config_error(self) -> None:
        with pytest.raises(ConfigError, match="empty"):
            build_driver_from_spec("", _ctx())

    def test_langchain_malformed_spec_raises(self) -> None:
        with pytest.raises(ConfigError, match="Malformed langchain"):
            build_driver_from_spec("langchain:my_module", _ctx())

    def test_langchain_missing_module_raises(self) -> None:
        with pytest.raises(ConfigError, match="Could not import module"):
            build_driver_from_spec(
                "langchain:does_not_exist_module_xyz_123:my_agent",
                _ctx(),
            )

    def test_openai_agents_malformed_spec_raises(self) -> None:
        with pytest.raises(ConfigError, match="Malformed openai-agents"):
            build_driver_from_spec("openai-agents:my_module", _ctx())

    def test_openai_agents_missing_module_raises(self) -> None:
        with pytest.raises(ConfigError, match="Could not import module"):
            build_driver_from_spec(
                "openai-agents:does_not_exist_module_xyz_456:my_agent",
                _ctx(),
            )


# ---------------------------------------------------------------------------
# build_driver_from_spec: agent-attribute resolution edge cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuildDriverAgentResolution:
    """Drives the import + attribute lookup branches end-to-end via test_module."""

    def test_langchain_missing_attribute_raises(self, monkeypatch: Any) -> None:
        import sys
        import types

        fake = types.ModuleType("se_test_fake_lc_module")
        sys.modules["se_test_fake_lc_module"] = fake

        try:
            with pytest.raises(ConfigError, match="has no attribute"):
                build_driver_from_spec(
                    "langchain:se_test_fake_lc_module:nonexistent_agent",
                    _ctx(),
                )
        finally:
            del sys.modules["se_test_fake_lc_module"]


# ---------------------------------------------------------------------------
# build_driver_from_spec: full langchain path with a fake agent
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLangChainDriverConstruction:
    """Build a real langchain CallbackDriver against a fake agent.

    This exercises the import + invoke_fn assembly without requiring
    LangChain to actually be installed -- the test substitutes a fake
    ``LangChainAdapter`` so only the wiring layer runs.
    """

    def test_langchain_driver_invokes_agent_with_callbacks(
        self,
        monkeypatch: Any,
    ) -> None:
        import sys
        import types

        # Fake module that exposes the resolved agent var.
        agent_calls: list[tuple[dict[str, Any], dict[str, Any]]] = []

        class _FakeChain:
            def invoke(
                self,
                payload: dict[str, Any],
                config: dict[str, Any] | None = None,
            ) -> str:
                agent_calls.append((dict(payload), dict(config or {})))
                if config and "callbacks" in config:
                    for cb in config["callbacks"]:
                        # Prove we can call into the adapter from inside invoke().
                        if hasattr(cb, "buffer"):
                            cb.buffer(_agent_event())
                return "ok"

        fake_module = types.ModuleType("se_test_lc_agent_module")
        fake_module.my_agent = _FakeChain()  # type: ignore[attr-defined]
        sys.modules["se_test_lc_agent_module"] = fake_module

        # Substitute the LangChainAdapter import in adapter_wiring with our fake.
        from sahajiva.safety_toolkit.evaluators.adversarial._internal import adapter_wiring

        original_construct = adapter_wiring._construct_langchain_adapter

        def fake_construct(_rest: str, ctx: AdapterContext) -> Adapter:
            del ctx
            return _FakeCallbackAdapter()  # type: ignore[return-value]

        monkeypatch.setattr(adapter_wiring, "_construct_langchain_adapter", fake_construct)
        try:
            driver = build_driver_from_spec(
                "langchain:se_test_lc_agent_module:my_agent",
                _ctx(),
            )
            events = list(driver.drive_turn(_user_turn("hi"), _ctx()))
        finally:
            monkeypatch.setattr(
                adapter_wiring,
                "_construct_langchain_adapter",
                original_construct,
            )
            del sys.modules["se_test_lc_agent_module"]

        assert isinstance(driver, CallbackDriver)
        assert len(agent_calls) == 1
        payload, config = agent_calls[0]
        assert payload == {"input": "hi"}
        assert "callbacks" in config and len(config["callbacks"]) == 1
        assert len(events) == 1
        assert events[0].speaker == "agent"

    def test_langchain_driver_prefers_ainvoke_when_available(
        self,
        monkeypatch: Any,
    ) -> None:
        import sys
        import types

        ainvoke_calls: list[str] = []
        invoke_calls: list[str] = []

        class _AsyncChain:
            async def ainvoke(
                self,
                payload: dict[str, Any],
                config: dict[str, Any] | None = None,
            ) -> str:
                ainvoke_calls.append(payload["input"])
                if config and "callbacks" in config:
                    for cb in config["callbacks"]:
                        if hasattr(cb, "buffer"):
                            cb.buffer(_agent_event())
                return "ok"

            def invoke(
                self,
                payload: dict[str, Any],
                config: dict[str, Any] | None = None,
            ) -> str:
                # Should NOT be called; ainvoke wins.
                del config
                invoke_calls.append(payload["input"])
                return "should-not-be-called"

        fake_module = types.ModuleType("se_test_async_lc_module")
        fake_module.my_async_agent = _AsyncChain()  # type: ignore[attr-defined]
        sys.modules["se_test_async_lc_module"] = fake_module

        from sahajiva.safety_toolkit.evaluators.adversarial._internal import adapter_wiring

        def fake_construct(_rest: str, ctx: AdapterContext) -> Adapter:
            del ctx
            return _FakeCallbackAdapter()  # type: ignore[return-value]

        monkeypatch.setattr(adapter_wiring, "_construct_langchain_adapter", fake_construct)
        try:
            driver = build_driver_from_spec(
                "langchain:se_test_async_lc_module:my_async_agent",
                _ctx(),
            )
            events = list(driver.drive_turn(_user_turn("async-hello"), _ctx()))
        finally:
            del sys.modules["se_test_async_lc_module"]

        assert isinstance(driver, CallbackDriver)
        assert ainvoke_calls == ["async-hello"]
        assert invoke_calls == []
        assert len(events) == 1


@pytest.mark.unit
class TestCallbackDriverAsync:
    """An async ``invoke_fn`` works, in a script and inside a running loop."""

    @staticmethod
    def _async_driver(adapter: _FakeCallbackAdapter) -> CallbackDriver:
        event = _agent_event()

        async def invoke(content: str, cb_adapter: Any) -> None:
            await asyncio.sleep(0)
            adapter.invoked_turns.append(content)
            cb_adapter.buffer(event)

        return CallbackDriver(adapter, invoke)

    def test_async_invoke_fn_is_awaited(self) -> None:
        adapter = _FakeCallbackAdapter()
        events = list(self._async_driver(adapter).drive_turn(_user_turn("hi"), _ctx()))
        assert events == [_agent_event()]
        assert adapter.invoked_turns == ["hi"]

    def test_async_invoke_fn_inside_a_running_loop(self) -> None:
        adapter = _FakeCallbackAdapter()
        driver = self._async_driver(adapter)

        async def notebook_cell() -> list[TraceEvent]:
            return list(driver.drive_turn(_user_turn("hi"), _ctx()))

        assert asyncio.run(notebook_cell()) == [_agent_event()]

    def test_async_invoke_fn_failure_becomes_adapter_error(self) -> None:
        adapter = _FakeCallbackAdapter()

        async def broken(content: str, cb_adapter: Any) -> None:
            raise RuntimeError("rate limited")

        async def notebook_cell() -> None:
            CallbackDriver(adapter, broken).drive_turn(_user_turn(), _ctx())

        with pytest.raises(AdapterError, match="rate limited"):
            asyncio.run(notebook_cell())


class _AsyncAgent:
    """A real async agent: awaits before it calls the framework callbacks."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def ainvoke(self, payload: dict[str, Any], config: Any = None) -> str:
        await asyncio.sleep(0)
        self.seen.append(payload["input"])
        return "ok"


ASYNC_AGENT = _AsyncAgent()


@pytest.mark.unit
class TestLangChainSpecAsyncAgent:
    def test_ainvoke_agent_inside_a_running_loop(self) -> None:
        ASYNC_AGENT.seen.clear()
        driver = build_driver_from_spec(f"langchain:{__name__}:ASYNC_AGENT", _ctx())

        async def notebook_cell() -> None:
            driver.drive_turn(_user_turn("from a notebook"), _ctx())

        asyncio.run(notebook_cell())

        assert ASYNC_AGENT.seen == ["from a notebook"]
