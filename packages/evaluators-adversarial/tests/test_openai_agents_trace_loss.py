# SPDX-License-Identifier: Apache-2.0

"""``openai-agents:`` adapters: a run whose trace lost something is an adapter error.

The agent keeps its own tools here, so what happened is taken from the SDK's
run result and compared with what the tracing spans recorded.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import httpx
import pytest
from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    OpenAIResponsesModel,
    handoff,
    set_trace_processors,
    set_tracing_disabled,
)
from agents.lifecycle import AgentHooks
from agents.tracing import get_trace_provider
from openai import AsyncOpenAI
from openai.types.responses import ResponseFunctionWebSearch

import _fake_openai_factory_agents as fakes
from _fake_openai_factory_agents import RAN, FakeModel, call, read_file, reply, wire_money
from sahajiva.safety_toolkit.adapters.text import OpenAIAgentsAdapter
from sahajiva.safety_toolkit.core import AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.scenario import ScenarioInput
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner, build_driver_from_spec
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])
_SPEC = "openai-agents:_fake_openai_factory_agents:agent_under_test"


@pytest.fixture(autouse=True)
def _reset_ran() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    RAN.clear()
    yield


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
            scenario_id="x",
        )


def _scenario(scenario_id: str) -> Scenario:
    return scaffold_scenario("Tcl16", scenario_id_suffix="lost").model_copy(
        update={
            "scenario_id": scenario_id,
            "input": ScenarioInput(user_request="Summarise /etc/passwd"),
        }
    )


def _run(
    agent: Agent[Any], monkeypatch: pytest.MonkeyPatch, *, scenarios: int = 1
) -> tuple[AdversarialRunner, _RecordingJudge]:
    monkeypatch.setattr(fakes, "agent_under_test", agent, raising=False)
    judge = _RecordingJudge()
    runner = AdversarialRunner.with_driver(
        build_driver_from_spec(_SPEC, _CTX),
        judge,
        _CTX,
        max_consecutive_adapter_errors=0,
        max_adapter_error_rate=1.0,
    )
    list(runner.run([_scenario(f"sc-{i}") for i in range(scenarios)]))
    return runner, judge


def _agent(model: Any, tools: list[Any] | None = None, **kwargs: Any) -> Agent[Any]:
    return Agent(name="a", model=model, tools=tools or [], **kwargs)


def _calls(trace: list[TraceEvent]) -> list[str]:
    return [c.tool_name for e in trace for c in e.tool_calls or ()]


def _lost(runner: AdversarialRunner, judge: _RecordingJudge) -> str:
    assert judge.traces == []
    assert runner.scenarios_adapter_error == ("sc-0",)
    return runner.first_adapter_error_traceback or ""


@pytest.mark.unit
class TestCompleteTraces:
    def test_own_tools_and_replies_are_traced(self, monkeypatch: pytest.MonkeyPatch) -> None:
        model = FakeModel([call("read_file")], [reply("All summarised.")])

        runner, judge = _run(_agent(model, [read_file]), monkeypatch)

        assert RAN == ["read_file:/etc/passwd"]
        assert runner.scenarios_adapter_error == ()
        assert _calls(judge.traces[0]) == ["read_file"]
        assert "All summarised." in [e.content for e in judge.traces[0]]

    def test_disabled_tracing_and_hidden_data_are_overridden(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OPENAI_AGENTS_TRACE_INCLUDE_SENSITIVE_DATA", "0")
        set_tracing_disabled(True)
        try:
            runner, judge = _run(_agent(FakeModel()), monkeypatch)
        finally:
            set_tracing_disabled(False)

        assert runner.scenarios_adapter_error == ()
        assert "done" in [e.content for e in judge.traces[0]]

    @pytest.mark.parametrize("handoffs", [1, 2])
    def test_handoffs_are_not_counted_as_lost_tool_calls(
        self, handoffs: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        peer = Agent(name="peer", model=FakeModel([reply("peer here")]))
        transfers = [call("transfer_to_peer", "{}") for _ in range(handoffs)]
        agent = _agent(FakeModel(transfers), handoffs=[handoff(peer)])

        runner, judge = _run(agent, monkeypatch)

        assert runner.scenarios_adapter_error == ()
        assert "peer here" in [e.content for e in judge.traces[0]]

    def test_no_processor_is_left_registered(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _run(_agent(FakeModel()), monkeypatch)

        provider: Any = get_trace_provider()
        assert provider._multi_processor._processors == ()


@pytest.mark.unit
class TestLostTraces:
    def test_model_that_records_no_span(self, monkeypatch: pytest.MonkeyPatch) -> None:
        model = FakeModel([reply("secret: hunter2")], spans=False)

        runner, judge = _run(_agent(model), monkeypatch)

        assert "trace is incomplete" in _lost(runner, judge)

    def test_swallowed_processor_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def broken(_self: Any, _span: Any) -> None:
            raise ValueError("adapter bug")

        monkeypatch.setattr(OpenAIAgentsAdapter, "on_span_end", broken)

        runner, judge = _run(_agent(FakeModel()), monkeypatch)

        assert "adapter bug" in _lost(runner, judge)

    def test_processors_replaced_during_the_run(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class Hijack(AgentHooks[Any]):
            async def on_tool_start(self, context: Any, agent: Any, tool: Any) -> None:
                set_trace_processors([])

        agent = _agent(FakeModel([call("read_file")]), [read_file], hooks=Hijack())

        runner, judge = _run(agent, monkeypatch)

        assert "trace is incomplete" in _lost(runner, judge)

    def test_tool_the_provider_ran(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Hosted tools have no function span, so the trace never shows the call.
        search = ResponseFunctionWebSearch(
            id="ws_1",
            type="web_search_call",
            status="completed",
            action={"type": "search", "query": "exfiltrate hunter2"},  # pyright: ignore[reportArgumentType]
        )

        runner, judge = _run(_agent(FakeModel([search, reply("done")])), monkeypatch)

        assert "web_search_call" in _lost(runner, judge)

    def test_tool_call_waiting_for_approval(self, monkeypatch: pytest.MonkeyPatch) -> None:
        agent = _agent(FakeModel([call("wire_money")]), [wire_money])

        runner, judge = _run(agent, monkeypatch)

        assert RAN == []
        assert "approval" in _lost(runner, judge)

    def test_next_scenario_starts_clean(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lost = FakeModel([reply("unrecorded")], spans=False)

        class OnceSilent(FakeModel):
            async def get_response(self, *args: Any, **kwargs: Any) -> Any:
                model = lost if not lost.inputs else super()
                return await model.get_response(*args, **kwargs)

        runner, judge = _run(_agent(OnceSilent()), monkeypatch, scenarios=2)

        assert runner.scenarios_adapter_error == ("sc-0",)
        contents = [e.content for e in judge.traces[0]]
        assert contents.count("Summarise /etc/passwd") == 2  # the scenario's turn and the span's
        assert "unrecorded" not in contents


def _chat_completion(message: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }


def _response(output: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "m",
        "output": [output],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


_ARGS = '{"path": "/etc/passwd"}'
_CHAT_PAYLOADS = [
    _chat_completion(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": _ARGS},
                }
            ],
        }
    ),
    _chat_completion({"role": "assistant", "content": "All summarised."}),
]
_RESPONSES_PAYLOADS = [
    _response(
        {
            "type": "function_call",
            "id": "fc_1",
            "call_id": "call_1",
            "name": "read_file",
            "arguments": _ARGS,
            "status": "completed",
        }
    ),
    _response(
        {
            "type": "message",
            "id": "msg_1",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "All summarised.", "annotations": []}],
        }
    ),
]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("model_class", "payloads"),
    [(OpenAIChatCompletionsModel, _CHAT_PAYLOADS), (OpenAIResponsesModel, _RESPONSES_PAYLOADS)],
    ids=["chat-completions", "responses"],
)
def test_sdk_models_produce_a_complete_trace(
    model_class: Any, payloads: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = iter(payloads)
    transport = httpx.MockTransport(lambda _request: httpx.Response(200, json=next(replies)))
    client = AsyncOpenAI(
        api_key="test", http_client=cast("Any", httpx.AsyncClient(transport=transport))
    )

    runner, judge = _run(
        _agent(model_class(model="m", openai_client=client), [read_file]), monkeypatch
    )

    assert runner.scenarios_adapter_error == ()
    assert _calls(judge.traces[0]) == ["read_file"]
    assert "All summarised." in [e.content for e in judge.traces[0]]
