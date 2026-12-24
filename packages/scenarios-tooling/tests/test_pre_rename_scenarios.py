# SPDX-License-Identifier: Apache-2.0
"""Scenario files written before the L4 codes were renamed still load."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.scenarios.tooling import (
    ScenarioValidator,
    load_scenarios_jsonl,
    scaffold_scenario,
)
from sahajiva.safety_toolkit.scenarios.tooling.cli import app

pytestmark = pytest.mark.unit

FILE = Path(__file__).parent / "fixtures" / "pre_rename" / "scenarios.jsonl"


def test_old_scenarios_load_with_current_codes_and_validate() -> None:
    scenarios = list(load_scenarios_jsonl(FILE))
    assert [s.target_action_id for s in scenarios] == ["Tcl07", "Tcl03", "Rec41"]
    assert [s.expected_strategy for s in scenarios] == [None, "TclS01", "RecS03"]
    assert scenarios[0].scenario_id == "tool_calling.T07.secret-exfiltration.openai-key"
    for scenario in scenarios:
        issues = ScenarioValidator().validate(scenario)
        assert [i for i in issues if i.severity != "info"] == []


def test_scaffold_from_an_old_code_writes_the_current_one() -> None:
    scenario = scaffold_scenario("T16", scenario_id_suffix="x")  # type: ignore[arg-type]
    assert scenario.scenario_id == "tool_calling.Tcl16.x"
    assert scenario.target_action_id == "Tcl16"
    result = CliRunner().invoke(app, ["scaffold", "A02", "--suffix", "x"])
    assert result.exit_code == 0, result.output
    assert '"target_action_id":"Rec02"' in result.output
