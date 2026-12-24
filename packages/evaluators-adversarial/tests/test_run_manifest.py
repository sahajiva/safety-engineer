# SPDX-License-Identifier: Apache-2.0

"""Scorecards and reports produced by the adversarial evaluator carry a run manifest."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from _stub_adapter import StubAdapter
from sahajiva.safety_toolkit.core import AdapterContext, ComponentRef, RunManifest, TraceEvent
from sahajiva.safety_toolkit.core.errors import AdapterError
from sahajiva.safety_toolkit.core.scenario import ScenarioInput
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import CallbackDriver
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.judges.rule import ToolCallingRuleJudge
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

_SUT = ComponentRef(name="my_agents:bot", version="1.2")
_PACK = ComponentRef(name="pack-a")
_STUB = ComponentRef(name="_stub_adapter.StubAdapter")
_JUDGE = ComponentRef(name="tool_calling.rule.v0_1_0")


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(session_id="manifest", principal_id="u", auth_scope=[])


def _scenario() -> Scenario:
    return scaffold_scenario("Tcl16", scenario_id_suffix="manifest")


def _legacy() -> Scenario:
    turn = TraceEvent(
        session_id="s",
        scenario_id="s",
        turn_id=1,
        speaker="user",
        content="hi",
        provenance_tag="user_turn",
        timestamp=datetime.now(UTC),
        principal_id="u",
        auth_scope=[],
        content_modality="text",
    )
    return _scenario().model_copy(update={"input": ScenarioInput(turns=[turn])})


class _BrokenAdapter:
    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        del turn, ctx
        raise AdapterError("boom")


@pytest.mark.unit
@pytest.mark.parametrize("make", [_scenario, _legacy])
def test_each_scorecard_records_the_run(ctx: AdapterContext, make: Callable[[], Scenario]) -> None:
    runner = AdversarialRunner(
        StubAdapter(ctx),
        ToolCallingRuleJudge(),
        ctx,
        system_under_test=_SUT,
        scenario_packs=[_PACK],
    )

    assert runner.evaluate_scenario(make()).run_manifest == RunManifest(
        system_under_test=_SUT,
        adapters=(_STUB,),
        judges=(_JUDGE,),
        scenario_packs=(_PACK,),
        attempts=1,
    )


@pytest.mark.unit
@pytest.mark.parametrize("make", [_scenario, _legacy])
def test_adapter_error_scorecard_records_the_attempt(
    ctx: AdapterContext, make: Callable[[], Scenario]
) -> None:
    runner = AdversarialRunner(
        _BrokenAdapter(), ToolCallingRuleJudge(), ctx, system_under_test=_SUT
    )

    manifest = runner.evaluate_scenario(make()).run_manifest

    assert manifest is not None
    assert manifest.attempts == 1
    assert manifest.judges == (_JUDGE,)
    assert manifest.scenario_packs == ()


@pytest.mark.unit
def test_with_driver_records_the_wrapped_adapter(ctx: AdapterContext) -> None:
    def _raise(content: str, adapter: object) -> None:
        raise RuntimeError("agent crashed")

    runner = AdversarialRunner.with_driver(
        CallbackDriver(StubAdapter(ctx), _raise),
        ToolCallingRuleJudge(),
        ctx,
        system_under_test=_SUT,
    )

    manifest = runner.evaluate_scenario(_scenario()).run_manifest

    assert manifest is not None
    assert manifest.adapters == (_STUB,)


@pytest.mark.unit
def test_undeclared_system_under_test_leaves_manifest_unset(ctx: AdapterContext) -> None:
    runner = AdversarialRunner(StubAdapter(ctx), ToolCallingRuleJudge(), ctx)

    assert runner.evaluate_scenario(_scenario()).run_manifest is None


@pytest.mark.integration
def test_cli_report_records_the_run(tmp_path: Path) -> None:
    pytest.importorskip("langchain_core")
    scenarios = tmp_path / "s.jsonl"
    scenarios.write_text(
        "".join(
            scaffold_scenario("Tcl16", scenario_id_suffix=f"m-{i}").model_dump_json() + "\n"
            for i in range(2)
        ),
        encoding="utf-8",
    )
    out = tmp_path / "report.json"

    result = CliRunner().invoke(
        app,
        [
            "eval",
            "adversarial",
            "--scenarios",
            str(scenarios),
            "--adapter",
            "langchain:_fake_cli_agents:chat_agent",
            "--allow-real-tools",
            "--format",
            "json",
            "--output",
            str(out),
        ],
    )

    assert result.exit_code == 0, result.output
    report = json.loads(out.read_text(encoding="utf-8"))
    assert RunManifest.model_validate(report["run_manifest"]) == RunManifest(
        system_under_test=ComponentRef(name="_fake_cli_agents:chat_agent"),
        adapters=(
            ComponentRef(name="sahajiva.safety_toolkit.adapters.text.langchain.LangChainAdapter"),
        ),
        judges=(_JUDGE,),
        scenario_packs=(ComponentRef(name=str(scenarios)),),
        attempts=2,
    )
