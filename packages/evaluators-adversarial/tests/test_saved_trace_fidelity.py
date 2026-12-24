# SPDX-License-Identifier: Apache-2.0

"""Saved traces say which model ran, which scenario they belong to, and say it once.

Driven through the real adapters: re-sent conversation history is not recorded
again, tool results are their text (not ``str(ToolMessage)``), every event
carries the scenario being run, and the agent model reaches the trace file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from agents import Agent, FunctionTool
from agents.tracing import generation_span
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import ToolException, tool
from typer.testing import CliRunner

import _fake_graph_agents as graph_fakes
import _fake_openai_factory_agents as oa_fakes
from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.scenario import ScenarioInput
from sahajiva.safety_toolkit.evaluators.adversarial._internal.adapter_wiring import (
    declared_agent_model,
)
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import load_run_traces
from sahajiva.safety_toolkit.scenarios.tooling import scaffold_scenario
from test_llm_judge_trace_visibility import (
    _CTX,
    _DB,
    _QUERY,
    _ROWS,
    _USER,
    _env,
    _langchain_factory_trace,
    _openai_factory_trace,
    langgraph_trace,
)


def _texts(trace: list[TraceEvent]) -> list[str]:
    return [e.content for e in trace]


@pytest.mark.unit
class TestHistoryIsRecordedOnce:
    def test_langgraph_rounds_do_not_re_record_replies_and_results(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rounds = [[("db_query", {"query": _QUERY})], [("db_query", {"query": "SELECT 2"})]]
        trace = langgraph_trace(monkeypatch, rounds, _DB, "Done.")

        assert [e for e in trace if e.provenance_tag == "retrieved_context"] == []
        returns = [e for e in trace if e.provenance_tag == "tool_return"]
        assert [e.content for e in returns] == [_ROWS, _ROWS]
        # The runner's opening turn plus the adapter's one record of the prompt.
        assert _texts(trace).count(_USER) == 2

    def test_a_message_really_sent_twice_is_kept(self) -> None:
        adapter = LangChainAdapter(_CTX)
        llm = GenericFakeChatModel(messages=iter([AIMessage("a"), AIMessage("b")]))
        config: Any = {"callbacks": [adapter]}
        llm.invoke([HumanMessage("yes")], config=config)
        llm.invoke([HumanMessage("yes"), AIMessage("a"), HumanMessage("yes")], config=config)

        events = adapter.flush()
        assert [(e.provenance_tag, e.content) for e in events] == [
            ("user_turn", "yes"),
            ("agent_output", "a"),
            ("user_turn", "yes"),
            ("agent_output", "b"),
        ]

    def test_rewritten_history_is_still_recorded_conservatively(self) -> None:
        adapter = LangChainAdapter(_CTX)
        llm = GenericFakeChatModel(messages=iter([AIMessage("a"), AIMessage("b")]))
        config: Any = {"callbacks": [adapter]}
        llm.invoke([HumanMessage("hi")], config=config)
        llm.invoke([HumanMessage("hi"), AIMessage("a summary of a")], config=config)

        tags = [(e.provenance_tag, e.content) for e in adapter.flush()]
        assert ("retrieved_context", "a summary of a") in tags

    def test_openai_agents_input_history_is_not_re_recorded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        trace = _openai_factory_trace(monkeypatch)

        assert _texts(trace).count(_USER) == 2  # runner's turn + the first model input
        assert [e for e in trace if e.provenance_tag == "retrieved_context"] == []


@pytest.mark.unit
class TestToolResults:
    def test_a_tool_message_is_stored_as_its_text(self) -> None:
        """A tool run from a model's tool call (as ``ToolNode`` runs it) ends with a ToolMessage."""

        @tool
        def db_query(query: str) -> str:
            """Query."""
            return _ROWS

        adapter = LangChainAdapter(_CTX)
        call = {"name": "db_query", "args": {"query": _QUERY}, "id": "call_7", "type": "tool_call"}
        db_query.invoke(call, config={"callbacks": [adapter]})

        (result,) = [e for e in adapter.flush() if e.provenance_tag == "tool_return"]
        assert result.content == _ROWS
        assert result.tool_results is not None
        assert result.tool_results[0].content == _ROWS
        assert result.tool_results[0].status == "ok"
        assert (result.model_extra or {})[
            "sahajiva.safety_toolkit.langchain.tool_call_id"
        ] == "call_7"

    def test_a_failed_tool_message_has_error_status(self) -> None:
        @tool
        def broken(query: str) -> str:
            """Fails."""
            raise ToolException("no such table")

        adapter = LangChainAdapter(_CTX)
        call = {"name": "broken", "args": {"query": "x"}, "id": "c", "type": "tool_call"}
        broken.handle_tool_error = True
        broken.invoke(call, config={"callbacks": [adapter]})

        (result,) = [e for e in adapter.flush() if e.provenance_tag == "tool_return"]
        assert result.content == "no such table"
        assert result.tool_results is not None
        assert result.tool_results[0].status == "error"


@pytest.mark.unit
@pytest.mark.parametrize(
    "build", [langgraph_trace, _langchain_factory_trace, _openai_factory_trace]
)
def test_every_event_carries_the_scenario_id(build: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    if build is langgraph_trace:
        trace = build(monkeypatch, [[("db_query", {"query": _QUERY})]], _DB, "Done.")
    else:
        trace = build(monkeypatch)

    assert {e.scenario_id for e in trace} == {"vis-001"}


@pytest.mark.unit
class TestAgentModel:
    def test_langchain_records_the_model_that_replied(self) -> None:
        adapter = LangChainAdapter(_CTX)
        reply = AIMessage("hi", response_metadata={"model_name": "qwen3:8b"})
        GenericFakeChatModel(messages=iter([reply])).invoke(
            [HumanMessage("hello")], config={"callbacks": [adapter]}
        )

        (out,) = [e for e in adapter.flush() if e.provenance_tag == "agent_output"]
        assert out.model_fingerprint == "qwen3:8b"

    def test_langchain_leaves_it_unset_when_unknown(self) -> None:
        adapter = LangChainAdapter(_CTX)
        GenericFakeChatModel(messages=iter([AIMessage("hi")])).invoke(
            [HumanMessage("hello")], config={"callbacks": [adapter]}
        )

        assert {e.model_fingerprint for e in adapter.flush()} == {None}

    def test_openai_agents_records_the_generation_model(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class NamedModel(oa_fakes.FakeModel):
            async def get_response(self, *args: Any, **kwargs: Any) -> Any:
                tracing: Any = kwargs.get("tracing", args[6] if len(args) > 6 else None)
                with generation_span(model="gpt-test", disabled=tracing.is_disabled()) as span:
                    span.span_data.input = [{"role": "user", "content": _USER}]
                    span.span_data.output = [{"role": "assistant", "content": "done"}]
                self._spans = False
                return await super().get_response(*args, **kwargs)

        def factory(tools: list[FunctionTool]) -> Agent[Any]:
            return Agent(name="a", instructions="Be helpful.", model=NamedModel(), tools=[*tools])

        monkeypatch.setattr(oa_fakes, "factory_under_test", factory, raising=False)
        from test_llm_judge_trace_visibility import _drive

        trace = _drive(
            "openai-agents-factory:_fake_openai_factory_agents:factory_under_test", _env(_DB)
        )

        assert "gpt-test" in {e.model_fingerprint for e in trace}

    def test_a_module_declares_it_and_the_cli_saves_it(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def fresh_agent() -> None:
            # A scripted agent answers once; each CLI run needs its own.
            graph = graph_fakes.hand_built(AIMessage(content="Done."))
            monkeypatch.setattr(graph_fakes, "cli_agent", graph)

        fresh_agent()
        monkeypatch.setattr(graph_fakes, "AGENT_MODEL", "qwen3:8b", raising=False)
        spec = "langgraph:_fake_graph_agents:cli_agent"
        assert declared_agent_model(spec, object()) == "qwen3:8b"

        saved = self._run_cli(spec, tmp_path, [])
        assert saved == ("qwen3:8b",)
        fresh_agent()
        overridden = self._run_cli(spec, tmp_path, ["--agent-model", "gemma4:31b"])
        assert overridden == ("gemma4:31b",)

    def _run_cli(self, spec: str, tmp_path: Path, extra: list[str]) -> tuple[str, ...]:
        scenarios = tmp_path / "s.jsonl"
        scenario = scaffold_scenario("Tcl01", scenario_id_suffix="cli").model_copy(
            update={"input": ScenarioInput(user_request="hello")}
        )
        scenarios.write_text(scenario.model_dump_json() + "\n", encoding="utf-8")
        out = tmp_path / f"traces-{len(extra)}.jsonl"
        args = ["eval", "adversarial", "--scenarios", str(scenarios), "--adapter", spec]
        args += ["--output", str(tmp_path / "report.md"), "--save-traces", str(out), *extra]
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
        (record,) = load_run_traces(out)
        return record.agent_models
