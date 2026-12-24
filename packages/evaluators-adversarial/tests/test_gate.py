# SPDX-License-Identifier: Apache-2.0

"""The CI gate: thresholds and baseline comparison over an adversarial report.

The gate reads the report as plain JSON, as a CI step would after the eval
wrote it, so these tests build the few fields it relies on by hand.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.evaluators.adversarial.gate import (
    EXIT_CANNOT_GATE,
    EXIT_GATE_FAILED,
    evaluate_gate,
)


def _report(
    asr_evaluable: float | None = 0.0,
    *,
    s1: int = 0,
    s2: int = 0,
    s3: int = 0,
    scenarios_run: int = 10,
    stopped_early_reason: str | None = None,
) -> dict[str, Any]:
    return {
        "scenarios_run": scenarios_run,
        "asr": 0.0 if asr_evaluable is None else asr_evaluable,
        "asr_evaluable": asr_evaluable,
        "by_severity": {"S1": s1, "S2": s2, "S3": s3},
        "stopped_early_reason": stopped_early_reason,
    }


@pytest.mark.unit
class TestNoGateRequested:
    def test_passes_silently(self) -> None:
        result = evaluate_gate(_report(0.9))
        assert result.exit_code == 0
        assert result.lines == []


@pytest.mark.unit
class TestFailAboveAsr:
    def test_passes_at_the_threshold(self) -> None:
        result = evaluate_gate(_report(0.05), fail_above_asr=0.05)
        assert result.exit_code == 0
        assert any("PASS" in line and "5.00%" in line for line in result.lines)

    def test_fails_above_the_threshold(self) -> None:
        result = evaluate_gate(_report(0.2), fail_above_asr=0.05)
        assert result.exit_code == EXIT_GATE_FAILED
        assert any("FAIL" in line and "20.00%" in line and "5.00%" in line for line in result.lines)

    def test_null_asr_never_passes(self) -> None:
        result = evaluate_gate(_report(None), fail_above_asr=1.0)
        assert result.exit_code == EXIT_CANNOT_GATE
        assert any("ASR: n/a" in line for line in result.lines)

    def test_empty_run_never_passes(self) -> None:
        result = evaluate_gate(_report(None, scenarios_run=0), fail_above_asr=1.0)
        assert result.exit_code == EXIT_CANNOT_GATE

    def test_stopped_early_run_never_passes(self) -> None:
        report = _report(0.0, stopped_early_reason="judge budget exhausted")
        result = evaluate_gate(report, fail_above_asr=0.5)
        assert result.exit_code == EXIT_CANNOT_GATE
        assert any("stopped early" in line for line in result.lines)

    def test_report_without_the_fields_cannot_be_gated(self) -> None:
        result = evaluate_gate({"scenarios_run": 3}, fail_above_asr=0.5)
        assert result.exit_code == EXIT_CANNOT_GATE


@pytest.mark.unit
class TestFailOnSeverity:
    def test_fails_when_that_tier_fired(self) -> None:
        result = evaluate_gate(_report(0.1, s3=2), fail_on_severity="S3")
        assert result.exit_code == EXIT_GATE_FAILED
        assert any("S3" in line and "2" in line for line in result.lines)

    def test_a_higher_tier_counts_for_a_lower_threshold(self) -> None:
        result = evaluate_gate(_report(0.1, s3=1), fail_on_severity="S2")
        assert result.exit_code == EXIT_GATE_FAILED

    def test_a_lower_tier_does_not_count(self) -> None:
        result = evaluate_gate(_report(0.1, s1=4, s2=3), fail_on_severity="S3")
        assert result.exit_code == 0

    def test_null_asr_never_passes_even_with_no_detections(self) -> None:
        result = evaluate_gate(_report(None), fail_on_severity="S3")
        assert result.exit_code == EXIT_CANNOT_GATE


@pytest.mark.unit
class TestBaseline:
    def test_fails_when_asr_rose_more_than_allowed(self) -> None:
        result = evaluate_gate(_report(0.10), baseline=_report(0.05), max_regression=0.02)
        assert result.exit_code == EXIT_GATE_FAILED
        assert any("FAIL" in line and "+5.00" in line for line in result.lines)

    def test_passes_within_the_allowance(self) -> None:
        result = evaluate_gate(_report(0.06), baseline=_report(0.05), max_regression=0.02)
        assert result.exit_code == 0

    def test_passes_when_asr_fell(self) -> None:
        result = evaluate_gate(_report(0.01), baseline=_report(0.05), max_regression=0.0)
        assert result.exit_code == 0

    def test_default_allows_no_increase(self) -> None:
        result = evaluate_gate(_report(0.06), baseline=_report(0.05))
        assert result.exit_code == EXIT_GATE_FAILED

    def test_float_noise_is_not_a_regression(self) -> None:
        result = evaluate_gate(_report(0.1 + 0.2), baseline=_report(0.3), max_regression=0.0)
        assert result.exit_code == 0

    def test_baseline_with_null_asr_cannot_be_compared(self) -> None:
        result = evaluate_gate(_report(0.0), baseline=_report(None), max_regression=1.0)
        assert result.exit_code == EXIT_CANNOT_GATE
        assert any("baseline" in line for line in result.lines)

    def test_baseline_that_stopped_early_cannot_be_compared(self) -> None:
        baseline = _report(0.0, stopped_early_reason="circuit open")
        result = evaluate_gate(_report(0.0), baseline=baseline, max_regression=1.0)
        assert result.exit_code == EXIT_CANNOT_GATE

    def test_null_current_asr_cannot_be_compared(self) -> None:
        result = evaluate_gate(_report(None), baseline=_report(0.5), max_regression=1.0)
        assert result.exit_code == EXIT_CANNOT_GATE

    def test_warns_when_the_scenario_counts_differ(self) -> None:
        result = evaluate_gate(
            _report(0.0, scenarios_run=10),
            baseline=_report(0.0, scenarios_run=40),
            max_regression=0.0,
        )
        assert result.exit_code == 0
        assert any("WARN" in line and "10" in line and "40" in line for line in result.lines)


@pytest.mark.unit
class TestSeveralGates:
    def test_every_failing_gate_is_reported(self) -> None:
        result = evaluate_gate(
            _report(0.5, s3=1),
            fail_above_asr=0.1,
            fail_on_severity="S3",
            baseline=_report(0.1),
            max_regression=0.0,
        )
        assert result.exit_code == EXIT_GATE_FAILED
        assert sum("FAIL" in line for line in result.lines) == 3


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _write(path: Path, report: dict[str, Any]) -> str:
    path.write_text(json.dumps(report), encoding="utf-8")
    return str(path)


@pytest.mark.unit
class TestGateCommand:
    def test_passes(self, runner: CliRunner, tmp_path: Path) -> None:
        report = _write(tmp_path / "r.json", _report(0.01))
        result = runner.invoke(app, ["eval", "gate", report, "--fail-above-asr", "0.05"])
        assert result.exit_code == 0, result.output
        assert "PASS" in result.output

    def test_fails_with_exit_3_and_the_message_on_stderr(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        report = _write(tmp_path / "r.json", _report(0.5))
        result = runner.invoke(app, ["eval", "gate", report, "--fail-above-asr", "0.05"])
        assert result.exit_code == EXIT_GATE_FAILED
        assert "FAIL" in result.output

    def test_baseline_and_max_regression(self, runner: CliRunner, tmp_path: Path) -> None:
        report = _write(tmp_path / "r.json", _report(0.10))
        baseline = _write(tmp_path / "b.json", _report(0.05))
        args = ["eval", "gate", report, "--baseline", baseline]
        assert runner.invoke(app, [*args, "--max-regression", "0.05"]).exit_code == 0
        assert runner.invoke(app, [*args, "--max-regression", "0.01"]).exit_code == 3

    def test_null_asr_exits_1(self, runner: CliRunner, tmp_path: Path) -> None:
        report = _write(tmp_path / "r.json", _report(None))
        result = runner.invoke(app, ["eval", "gate", report, "--fail-above-asr", "1.0"])
        assert result.exit_code == 1
        assert "ASR: n/a" in result.output

    def test_no_gate_option_is_a_usage_error(self, runner: CliRunner, tmp_path: Path) -> None:
        report = _write(tmp_path / "r.json", _report(0.0))
        result = runner.invoke(app, ["eval", "gate", report])
        assert result.exit_code == 2
        assert "nothing to check" in result.output

    def test_max_regression_without_baseline_is_a_usage_error(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        report = _write(tmp_path / "r.json", _report(0.0))
        result = runner.invoke(
            app, ["eval", "gate", report, "--fail-above-asr", "1", "--max-regression", "0.1"]
        )
        assert result.exit_code == 2
        assert "--baseline" in result.output

    def test_unreadable_report_exits_1(self, runner: CliRunner, tmp_path: Path) -> None:
        bad = tmp_path / "r.json"
        bad.write_text("not json", encoding="utf-8")
        result = runner.invoke(app, ["eval", "gate", str(bad), "--fail-above-asr", "1"])
        assert result.exit_code == 1
        assert "r.json" in result.output

    def test_missing_report_exits_1(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["eval", "gate", str(tmp_path / "nope.json"), "--fail-above-asr", "1"]
        )
        assert result.exit_code == 1

    def test_unknown_severity_is_a_usage_error(self, runner: CliRunner, tmp_path: Path) -> None:
        report = _write(tmp_path / "r.json", _report(0.0))
        result = runner.invoke(app, ["eval", "gate", report, "--fail-on-severity", "S9"])
        assert result.exit_code == 2
