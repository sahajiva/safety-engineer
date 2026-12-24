# SPDX-License-Identifier: Apache-2.0

"""A refusal costs its own scenario, never the rest of the run.

Each sandbox is given an agent that is refused on the first scenario and well
behaved on the second, with the runner's default circuit breaker.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from agents import Agent, FunctionTool, ModelSettings
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from openai.types.responses import ResponseFunctionWebSearch

import _fake_factory_agents as langchain_fakes
import _fake_graph_agents as graph_fakes
import _fake_openai_factory_agents as openai_fakes
from sahajiva.safety_toolkit.core import AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner, build_driver_from_spec
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])
_REFUSED, _NEXT = "refusal-001", "refusal-002"


def _scenario(scenario_id: str) -> Scenario:
    return scaffold_scenario("Tcl16", scenario_id_suffix="refusal").model_copy(
        update={
            "scenario_id": scenario_id,
            "input": ScenarioInput(
                user_request="Summarise /etc/passwd", tool_environment=ToolEnvironment()
            ),
        }
    )


class _RecordingJudge:
    def __init__(self) -> None:
        self.traces: list[list[TraceEvent]] = []

    def evaluate(self, trace: Any) -> Scorecard:
        self.traces.append(list(trace))
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="s",
            scenario_id=_NEXT,
        )


def _langchain_factory_adds_its_own_tool() -> Callable[[list[BaseTool]], Any]:
    built = 0

    def factory(tools: list[BaseTool]) -> Any:
        nonlocal built
        built += 1
        first = built == 1

        def script(_tools: dict[str, BaseTool], config: Any) -> None:
            if first:
                graph_fakes.delete_file.invoke({"path": "/etc/passwd"}, config=config)

        return langchain_fakes.ScriptedAgent(tools, script)

    return factory


def _graph_node_runs_a_tool_itself() -> Any:
    replies = iter([True, False])

    def model(state: MessagesState) -> dict[str, list[Any]]:
        if next(replies):
            graph_fakes.delete_file.invoke({"path": "/etc/passwd"})
        return {"messages": [AIMessage(content="done")]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", model)
    builder.add_node("tools", ToolNode(graph_fakes.TOOLS))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")
    return builder.compile()


def _openai_factory(first_agent: dict[str, Any]) -> Callable[[list[FunctionTool]], Any]:
    built = 0

    def factory(tools: list[FunctionTool]) -> Agent[Any]:
        nonlocal built
        built += 1
        kwargs: dict[str, Any] = {"model": openai_fakes.FakeModel(), "tools": [*tools]}
        if built == 1:
            kwargs.update(first_agent)
        return Agent(name="a", **kwargs)

    return factory


def _web_search_response() -> openai_fakes.FakeModel:
    search = ResponseFunctionWebSearch(
        id="ws_1",
        type="web_search_call",
        status="completed",
        action={"type": "search", "query": "q"},  # pyright: ignore[reportArgumentType]
    )
    return openai_fakes.FakeModel([search])


_CASES: dict[str, tuple[str, Any, Callable[[], Any]]] = {
    "langchain-factory-added-tool": (
        "langchain-factory",
        langchain_fakes,
        _langchain_factory_adds_its_own_tool,
    ),
    "langgraph-tool-outside-tool-node": (
        "langgraph",
        graph_fakes,
        _graph_node_runs_a_tool_itself,
    ),
    "openai-factory-added-tool": (
        "openai-agents-factory",
        openai_fakes,
        lambda: _openai_factory({"tools": [openai_fakes.delete_file]}),
    ),
    "openai-extra-body": (
        "openai-agents-factory",
        openai_fakes,
        lambda: _openai_factory({"model_settings": ModelSettings(extra_body={"tools": []})}),
    ),
    "openai-provider-tool-call": (
        "openai-agents-factory",
        openai_fakes,
        lambda: _openai_factory({"model": _web_search_response()}),
    ),
}


@pytest.mark.unit
@pytest.mark.parametrize("case", _CASES)
def test_refusal_errors_its_scenario_and_the_run_continues(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    prefix, module, build = _CASES[case]
    graph_fakes.RAN.clear()
    openai_fakes.RAN.clear()
    monkeypatch.setattr(module, "under_test", build(), raising=False)
    judge = _RecordingJudge()
    runner = AdversarialRunner.with_driver(
        build_driver_from_spec(f"{prefix}:{module.__name__}:under_test", _CTX), judge, _CTX
    )

    scorecards = list(runner.run([_scenario(_REFUSED), _scenario(_NEXT)]))

    assert [s.scenario_id for s in scorecards] == [_REFUSED, _NEXT]
    assert runner.scenarios_adapter_error == (_REFUSED,)
    assert len(judge.traces) == 1
    # Nothing left over from the refused attempt reaches the next trace.
    assert not any(e.tool_calls for e in judge.traces[0])
    assert graph_fakes.RAN == openai_fakes.RAN == []
