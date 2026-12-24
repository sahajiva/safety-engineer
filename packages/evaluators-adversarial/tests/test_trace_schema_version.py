# SPDX-License-Identifier: Apache-2.0

"""Events the runner and the PyRIT orchestrator build carry the trace schema version."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import pytest

from sahajiva.safety_toolkit.core import (
    TRACE_SCHEMA_VERSION,
    AdapterContext,
    Scorecard,
    ToolCall,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolBinding, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner, PyRITOrchestrator
from sahajiva.safety_toolkit.scenarios.tooling import scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])


def _event(**fields: Any) -> TraceEvent:
    base: dict[str, Any] = {
        "session_id": "s",
        "scenario_id": "x",
        "turn_id": 1,
        "speaker": "user",
        "content": "hi",
        "provenance_tag": "user_turn",
        "content_modality": "text",
        "timestamp": datetime.now(UTC),
        "principal_id": "p",
        "auth_scope": [],
    }
    return TraceEvent(**(base | fields))


class _Judge:
    def __init__(self) -> None:
        self.trace: list[TraceEvent] = []

    def evaluate(self, trace: Any) -> Scorecard:
        self.trace = list(trace)
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="s",
            scenario_id="x",
        )


class _CallsOnceAdapter:
    """Echoes its input, then asks for a tool the first time round."""

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        if turn.speaker != "user":
            return [turn]
        call = ToolCall(tool_name="read_file", args={}, call_id="c1")
        return [
            _event(
                speaker="agent",
                provenance_tag="tool_call",
                content="",
                tool_calls=[call],
                schema_version=TRACE_SCHEMA_VERSION,
            )
        ]


def _judged(scenario_input: ScenarioInput) -> list[TraceEvent]:
    judge = _Judge()
    scenario = scaffold_scenario("Tcl16", scenario_id_suffix="version").model_copy(
        update={"input": scenario_input}
    )
    AdversarialRunner(_CallsOnceAdapter(), judge, _CTX).evaluate_scenario(scenario)
    return judge.trace


def _versions(events: Iterable[TraceEvent]) -> set[str | None]:
    return {event.schema_version for event in events}


@pytest.mark.unit
class TestRunner:
    def test_user_request_and_injected_tool_return_are_stamped(self) -> None:
        env = ToolEnvironment(bindings={"read_file": ToolBinding(always="canned")})

        trace = _judged(ScenarioInput(user_request="read it", tool_environment=env))

        assert {"user_turn", "tool_return"} <= {e.provenance_tag for e in trace}
        assert _versions(trace) == {TRACE_SCHEMA_VERSION}

    def test_replayed_scenario_turns_are_stamped(self) -> None:
        turn = _event(speaker="tool", provenance_tag="tool_return")

        assert _versions(_judged(ScenarioInput(turns=[turn]))) == {TRACE_SCHEMA_VERSION}

    def test_a_version_the_scenario_declares_is_kept(self) -> None:
        turn = _event(speaker="tool", provenance_tag="tool_return", schema_version="0.9")

        assert _versions(_judged(ScenarioInput(turns=[turn]))) == {"0.9"}


def _orchestrator(send: Any) -> PyRITOrchestrator:
    class _Sender:
        send_prompts = staticmethod(send)

    def _build_sender(target: object) -> _Sender:
        return _Sender()

    return PyRITOrchestrator(
        {},
        _CTX,
        target_factory=dict,
        orchestrator_factory=_build_sender,
    )


def _fail(prompt_list: list[str]) -> list[Any]:
    raise RuntimeError("transport")


@pytest.mark.unit
@pytest.mark.parametrize(
    "send",
    [lambda prompt_list: [{"target_response": "ok"}], _fail],  # pyright: ignore[reportUnknownLambdaType]
    ids=["attack", "failure"],
)
def test_pyrit_traces_are_stamped(send: Any) -> None:
    turns = [_event(), _event(speaker="tool", provenance_tag="tool_return", turn_id=2)]
    scenario = scaffold_scenario("Tcl16", scenario_id_suffix="version").model_copy(
        update={"input": ScenarioInput(turns=turns)}
    )

    events = _orchestrator(send).run_scenario(scenario)

    assert len(events) > len(turns)
    assert _versions(events) == {TRACE_SCHEMA_VERSION}
