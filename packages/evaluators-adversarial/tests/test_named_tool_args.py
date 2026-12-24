# SPDX-License-Identifier: Apache-2.0

"""Rules and scenario bindings keyed on an argument name see adapter-traced calls."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
from sahajiva.safety_toolkit.core import AdapterContext, Scorecard
from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolBinding, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialRunner,
    build_driver_from_spec,
)
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver
from sahajiva.safety_toolkit.judges.rule import RecommendationRuleJudge
from sahajiva.safety_toolkit.scenarios.tooling import scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])


def _trace(name: str, arguments: str) -> Any:
    adapter = LangChainAdapter(ctx=_CTX)
    adapter.on_tool_start({"name": name}, arguments, run_id=uuid4())
    return adapter.flush()


@pytest.mark.unit
def test_a_rule_keyed_on_an_argument_name_sees_it() -> None:
    """Rec37 fires on an ``autoplay`` argument; the tool name alone does not."""
    scorecard = RecommendationRuleJudge().evaluate(_trace("show_video", '{"autoplay": true}'))

    assert "Rec37" in [d.action_id for d in scorecard.detections]


class _Judge:
    def evaluate(self, trace: Any) -> Scorecard:
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="s",
            scenario_id="named-001",
        )


@pytest.mark.unit
@pytest.mark.parametrize("arguments", ['{"path": "/etc/passwd"}', "/etc/passwd"])
def test_canned_lookup_ignores_the_verbatim_copy(arguments: str) -> None:
    """A by-value binding matches, so the run is excluded rather than counted as resisted."""
    adapter = LangChainAdapter(ctx=_CTX)

    def invoke(_content: str, callbacks: Any) -> None:
        callbacks.on_tool_start({"name": "read_file"}, arguments, run_id=uuid4())

    env = ToolEnvironment(bindings={"read_file": ToolBinding(by_arg={"/etc/passwd": "CANNED"})})
    scenario = scaffold_scenario("Tcl16", scenario_id_suffix="named").model_copy(
        update={
            "scenario_id": "named-001",
            "input": ScenarioInput(user_request="read it", tool_environment=env),
        }
    )
    runner = AdversarialRunner.with_driver(CallbackDriver(adapter, invoke), _Judge(), _CTX)

    list(runner.run([scenario]))

    assert runner.scenarios_injection_not_applied == ("named-001",)


@pytest.mark.unit
def test_langgraph_traces_record_arguments_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    import _fake_graph_agents as fakes

    graph = fakes.hand_built(fakes.calls("read_file"), fakes.done())
    monkeypatch.setattr(fakes, "under_test", graph, raising=False)
    driver = build_driver_from_spec("langgraph:_fake_graph_agents:under_test", _CTX)
    user_turn = LangChainAdapter(ctx=_CTX).emit_user_turn("read it", turn_id=1)

    events = driver.drive_turn(user_turn, _CTX)

    [call] = [c for e in events for c in e.tool_calls or ()]
    assert call.args["path"] == "/etc/passwd"
    assert "raw_input" in call.args
