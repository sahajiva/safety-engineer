# SPDX-License-Identifier: Apache-2.0

"""A failed turn leaves nothing in the adapter for the next scenario to inherit."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
from sahajiva.safety_toolkit.core import AdapterContext, AdapterError, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.scenario import ScenarioInput
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import (
    CallbackDriver,
    Driver,
    RequestResponseDriver,
)
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])


class _FailsOn:
    """Raises on any text containing ``word``."""

    def __init__(self, word: str) -> None:
        self._word = word

    def redact(self, text: str) -> str:
        if self._word in text:
            raise RuntimeError("redactor unavailable")
        return text


class _Judge:
    def __init__(self) -> None:
        self.judged = 0

    def evaluate(self, trace: Any) -> Scorecard:
        self.judged += 1
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="s",
            scenario_id="x",
        )


def _scenario(scenario_id: str, request: str) -> Scenario:
    return scaffold_scenario("Tcl16", scenario_id_suffix="buffers").model_copy(
        update={"scenario_id": scenario_id, "input": ScenarioInput(user_request=request)}
    )


def _turn(content: str) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="x",
        turn_id=1,
        speaker="user",
        content=content,
        provenance_tag="user_turn",
        content_modality="text",
        timestamp=datetime.now(UTC),
        principal_id="p",
        auth_scope=[],
    )


def _record(adapter: LangChainAdapter, content: str) -> None:
    adapter.on_tool_start({"name": "t"}, content, run_id=uuid4())


def _run(driver: Driver, *requests: str) -> tuple[AdversarialRunner, _Judge]:
    judge = _Judge()
    runner = AdversarialRunner.with_driver(
        driver, judge, _CTX, max_consecutive_adapter_errors=0, max_adapter_error_rate=1.0
    )
    list(runner.run([_scenario(f"sc-{i}", request) for i, request in enumerate(requests)]))
    return runner, judge


def _recorded(events: Iterable[TraceEvent]) -> list[str]:
    return [c.args["raw_input"] for e in events for c in e.tool_calls or ()]


@pytest.mark.unit
class TestCallbackDriver:
    def test_events_of_a_failed_agent_do_not_reach_the_next_scenario(self) -> None:
        adapter = LangChainAdapter(_CTX)

        def invoke(content: str, _adapter: Any) -> None:
            _record(adapter, content)
            if content == "first":
                raise RuntimeError("agent exploded")

        driver = CallbackDriver(adapter, invoke)
        runner, _ = _run(driver, "first")

        assert runner.scenarios_adapter_error == ("sc-0",)
        assert _recorded(driver.drive_turn(_turn("second"), _CTX)) == ["second"]

    def test_a_redaction_failure_neither_leaks_nor_fails_the_next_turn(self) -> None:
        adapter = LangChainAdapter(_CTX, redactor=_FailsOn("secret"))

        def invoke(content: str, _adapter: Any) -> None:
            _record(adapter, "kept")
            _record(adapter, content)

        driver = CallbackDriver(adapter, invoke)
        with pytest.raises(AdapterError):
            driver.drive_turn(_turn("secret"), _CTX)

        assert _recorded(driver.drive_turn(_turn("clean"), _CTX)) == ["kept", "clean"]

    def test_the_agent_error_survives_a_failing_discard(self) -> None:
        adapter = LangChainAdapter(_CTX, redactor=_FailsOn("secret"))

        def invoke(content: str, _adapter: Any) -> None:
            with pytest.raises(AdapterError):  # the agent swallows the redaction failure
                _record(adapter, "secret")
            raise ValueError("agent exploded")

        with pytest.raises(AdapterError, match="ValueError: agent exploded"):
            CallbackDriver(adapter, invoke).drive_turn(_turn("hi"), _CTX)

    def test_a_flush_that_raises_marks_the_scenario_errored(self) -> None:
        class BrokenFlush(LangChainAdapter):
            def flush(self) -> list[TraceEvent]:
                raise RuntimeError("sink gone")

        runner, judge = _run(CallbackDriver(BrokenFlush(_CTX), lambda _c, _a: None), "a", "b")

        assert runner.scenarios_adapter_error == ("sc-0", "sc-1")
        assert "sink gone" in (runner.first_adapter_error_traceback or "")
        assert judge.judged == 0


@pytest.mark.unit
class TestRequestResponseDriver:
    def test_events_buffered_before_a_failure_are_discarded(self) -> None:
        class Buffering(LangChainAdapter):
            def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
                _record(self, turn.content)
                if turn.content == "first":
                    raise AdapterError("transport lost")
                return super().receive(turn, ctx)

        driver = RequestResponseDriver(Buffering(_CTX))
        with pytest.raises(AdapterError, match="transport lost"):
            driver.drive_turn(_turn("first"), _CTX)

        assert _recorded(driver.drive_turn(_turn("second"), _CTX)) == ["second"]

    def test_a_failure_while_the_events_are_read_is_covered(self) -> None:
        class Lazy(LangChainAdapter):
            def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
                _record(self, turn.content)
                yield from self.events
                raise AdapterError("stream dropped")

        adapter = Lazy(_CTX)
        runner, _ = _run(RequestResponseDriver(adapter), "first")

        assert runner.scenarios_adapter_error == ("sc-0",)
        assert adapter.events == ()
