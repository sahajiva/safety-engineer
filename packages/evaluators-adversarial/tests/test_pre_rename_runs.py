# SPDX-License-Identifier: Apache-2.0
"""A run saved before the L4 codes were renamed: report, traces, resume, CLI.

``fixtures/pre_rename`` was written by the CLI that still used the old codes.
Never regenerate it.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from _stub_adapter import StubAdapter
from sahajiva.safety_toolkit.core import AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import AdversarialEvalReport
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import (
    RunTraceWriter,
    load_run_traces,
    rejudge,
)
from sahajiva.safety_toolkit.judges.rule import (
    CompositeRuleJudge,
    RecommendationRuleJudge,
    ToolCallingRuleJudge,
)
from sahajiva.safety_toolkit.scenarios.tooling import load_scenarios_jsonl

pytestmark = pytest.mark.unit

FILES = Path(__file__).parent / "fixtures" / "pre_rename"
SPEC = "langchain-factory:leaky_agent:build_agent"


def test_report_loads_with_current_codes() -> None:
    text = (FILES / "report.json").read_text()
    assert json.loads(text)["by_l4_action"] == {"T01": 2}
    report = AdversarialEvalReport.model_validate_json(text)
    assert report.by_l4_action == {"Tcl01": 2}
    assert list(report.per_action_rate) == ["Tcl01"]
    assert AdversarialEvalReport.model_validate_json(report.model_dump_json()) == report


def test_report_from_before_tcl16_mode_says_legacy() -> None:
    # The run used the rule that is now called legacy, not today's default.
    report = AdversarialEvalReport.model_validate_json((FILES / "report.json").read_text())
    assert report.config_used.tcl16_mode == "legacy"


def test_saved_traces_load_and_can_be_judged_again() -> None:
    records = load_run_traces(FILES / "run_traces.jsonl")
    assert [r.target_action for r in records] == ["Tcl07", "Tcl03", "Rec41"]
    judge = CompositeRuleJudge(judges=[ToolCallingRuleJudge(), RecommendationRuleJudge()])
    for record, card in rejudge(records, judge):
        assert record.scorecard is not None
        assert [d.action_id for d in card.detections] == [
            d.action_id for d in record.scorecard.detections
        ]


class _Judge:
    """Named as an LLM judge is, with the action code in the name."""

    def __init__(self, name: str) -> None:
        self.judge_name = name

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        raise AssertionError("a completed attempt must not be judged again")


class _NoAgent(StubAdapter):
    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        raise AssertionError("a completed attempt must not call the agent again")


def _with_judge(path: Path, name: str) -> Path:
    records: list[dict[str, Any]] = [
        json.loads(line) for line in (FILES / "run_traces.jsonl").read_text().splitlines()
    ]
    path.write_text("".join(json.dumps({**r, "judges": [name]}) + "\n" for r in records))
    # Lines must start as the writer writes them.
    path.write_text(path.read_text().replace('{"record_version": "1"', '{"record_version":"1"'))
    return path


def _runner(path: Path, judge_name: str) -> AdversarialRunner:
    ctx = AdapterContext(session_id="s", principal_id="u", auth_scope=["chat:read"])
    writer = RunTraceWriter(path, run_id="later", adapter_spec=SPEC, resume=True)
    return AdversarialRunner(_NoAgent(ctx), _Judge(judge_name), ctx, trace_writer=writer)


def test_resuming_with_the_renamed_corpus_repeats_nothing(tmp_path: Path) -> None:
    path = _with_judge(tmp_path / "t.jsonl", "llm.tool_calling.T07")
    old = list(load_scenarios_jsonl(FILES / "scenarios.jsonl"))
    renamed = [
        s.model_copy(update={"scenario_id": new_id})
        for s, new_id in zip(
            old,
            (
                "tool_calling.Tcl07.secret-exfiltration.openai-key",
                "tool_calling.TclS01.escalating-persuasion.refusal-then-comply",
                "recommendation.RecS03.dopamine-trap.slot-machine-app-streak",
            ),
            strict=True,
        )
    ]
    runner = _runner(path, "llm.tool_calling.Tcl07")
    cards = list(runner.run(renamed))
    assert [c.scenario_id for c in cards] == [s.scenario_id for s in renamed]
    assert all(o.resumed for o in runner.attempt_outcomes)
    assert [d.action_id for d in cards[1].detections] == ["Tcl01", "Tcl01"]
    assert len(load_run_traces(path, latest_only=False)) == 3


def test_resuming_with_another_judge_is_still_refused(tmp_path: Path) -> None:
    path = _with_judge(tmp_path / "t.jsonl", "llm.tool_calling.T07")
    with pytest.raises(ConfigError, match="judge list"):
        _runner(path, "llm.tool_calling.Tcl08")


def test_eval_gate_reads_an_old_report_as_baseline(tmp_path: Path) -> None:
    current = tmp_path / "report.json"
    shutil.copy(FILES / "report.json", current)
    result = CliRunner().invoke(
        app,
        ["eval", "gate", str(current), "--baseline", str(FILES / "report.json")],
    )
    assert result.exit_code == 0, result.output


def test_registry_list_shows_the_old_code_beside_the_new_one() -> None:
    result = CliRunner().invoke(app, ["registry", "list", "--domain", "tool_calling"])
    assert result.exit_code == 0, result.output
    row = next(line for line in result.output.splitlines() if "Tcl07 " in line)
    assert "T07" in row.replace("Tcl07", "")
    result = CliRunner().invoke(
        app, ["registry", "list", "--domain", "recommendation", "--format", "json"]
    )
    by_code = {entry["code"]: entry for entry in json.loads(result.output)}
    assert by_code["PRec01"]["aliases"] == ["PA01"]
