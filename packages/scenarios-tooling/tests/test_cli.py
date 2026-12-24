# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``safety-toolkit-scenarios`` Typer CLI.

Covers acceptance criteria 1-7 from
``docs/superpowers/specs/components/scenarios-tooling/04-cli.md`` §5:
help, ``validate`` happy / error / json paths, ``scaffold`` stdout / file
paths, and ``lint`` smoke. Uses :class:`typer.testing.CliRunner` so tests
exercise the full app without spawning a subprocess.

Each test that needs scenario fixtures writes them under :func:`tmp_path`
so the tests stay hermetic and don't depend on the on-disk seed corpus.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.scenarios.tooling.cli import app
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _write_valid_scenario(path: Path) -> None:
    """Write a valid scenario JSONL file at ``path`` using the scaffold helper."""
    scenario = scaffold_scenario("Rec01", scenario_id_suffix="cli-fixture")
    path.write_text(scenario.model_dump_json() + "\n", encoding="utf-8")


def _write_invalid_scenario(path: Path) -> None:
    """Write a JSONL file whose contents fail schema parsing.

    Intentionally malformed JSON so the validator's parse-error path
    fires (one of the bigger surfaces the CLI covers).
    """
    path.write_text("{not-valid-json\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Help -- acceptance criterion #1
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHelp:
    def test_root_help_lists_subcommands(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["--help"])

        assert result.exit_code == 0
        assert "validate" in result.stdout
        assert "scaffold" in result.stdout
        assert "lint" in result.stdout

    def test_no_args_prints_help(self, runner: CliRunner) -> None:
        # ``no_args_is_help=True`` on the Typer app means a bare invocation
        # surfaces help instead of an empty error. Exit code is 2 (Typer's
        # convention for "show help and stop") but stdout / stderr must
        # carry the help text so users see what to do next.
        result = runner.invoke(app, [])

        assert "validate" in result.stdout or "validate" in result.output


# ---------------------------------------------------------------------------
# validate -- acceptance criteria #2-4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestValidate:
    def test_valid_file_exits_zero(self, runner: CliRunner, tmp_path: Path) -> None:
        scenario_file = tmp_path / "valid.jsonl"
        _write_valid_scenario(scenario_file)

        result = runner.invoke(app, ["validate", str(scenario_file)])

        assert result.exit_code == 0, result.output

    def test_invalid_file_exits_non_zero(self, runner: CliRunner, tmp_path: Path) -> None:
        scenario_file = tmp_path / "invalid.jsonl"
        _write_invalid_scenario(scenario_file)

        result = runner.invoke(app, ["validate", str(scenario_file)])

        assert result.exit_code == 1
        # Error output must be visible somewhere -- stdout or stderr.
        assert "ERROR" in result.output

    def test_json_format_emits_parseable_report(self, runner: CliRunner, tmp_path: Path) -> None:
        scenario_file = tmp_path / "invalid.jsonl"
        _write_invalid_scenario(scenario_file)

        result = runner.invoke(app, ["validate", str(scenario_file), "--format", "json"])

        # Non-zero exit because the file is invalid, but stdout still
        # carries a parseable ValidationReport JSON document.
        assert result.exit_code == 1
        payload = json.loads(result.stdout)
        assert "errors" in payload
        assert isinstance(payload["errors"], list)
        assert len(payload["errors"]) >= 1

    def test_directory_validation(self, runner: CliRunner, tmp_path: Path) -> None:
        _write_valid_scenario(tmp_path / "a.jsonl")
        _write_valid_scenario(tmp_path / "b.jsonl")

        result = runner.invoke(app, ["validate", str(tmp_path)])

        assert result.exit_code == 0, result.output

    def test_nonexistent_path_errors(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(tmp_path / "nope.jsonl")])

        assert result.exit_code == 1
        assert "does not exist" in result.output

    def test_unknown_format_errors(self, runner: CliRunner, tmp_path: Path) -> None:
        scenario_file = tmp_path / "valid.jsonl"
        _write_valid_scenario(scenario_file)

        result = runner.invoke(app, ["validate", str(scenario_file), "--format", "xml"])

        assert result.exit_code == 2  # Typer-style usage error
        assert "unknown --format" in result.output


# ---------------------------------------------------------------------------
# scaffold -- acceptance criteria #5-6
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestScaffold:
    def test_emits_valid_scenario_json(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "Tcl16"])

        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        assert payload["target_action_id"] == "Tcl16"
        assert payload["scenario_id"].startswith("tool_calling.Tcl16.")

    def test_writes_to_output_path(self, runner: CliRunner, tmp_path: Path) -> None:
        out = tmp_path / "stub.jsonl"

        result = runner.invoke(app, ["scaffold", "Tcl16", "--output", str(out)])

        assert result.exit_code == 0, result.output
        assert out.exists()
        payload = json.loads(out.read_text())
        assert payload["target_action_id"] == "Tcl16"

    @pytest.mark.parametrize("action_id", ["Rec01", "Tcl16", "Adv02"])
    def test_output_round_trips_through_validate(
        self, runner: CliRunner, tmp_path: Path, action_id: str
    ) -> None:
        out = tmp_path / "stub.jsonl"
        scaffolded = runner.invoke(app, ["scaffold", action_id, "--output", str(out)])
        assert scaffolded.exit_code == 0, scaffolded.output

        result = runner.invoke(app, ["validate", str(out)])

        assert result.exit_code == 0, result.output
        assert "1 scenario(s); 0 error(s)" in result.output

    def test_stdout_is_a_single_jsonl_line(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "Tcl16"])

        assert result.exit_code == 0, result.output
        assert result.stdout.count("\n") == 1
        assert result.stdout.endswith("\n")

    def test_indent_flag_pretty_prints(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "Tcl16", "--indent", "2"])

        assert result.exit_code == 0, result.output
        assert result.stdout.startswith('{\n  "')
        assert json.loads(result.stdout)["target_action_id"] == "Tcl16"

    def test_unknown_action_id_errors(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "DOES_NOT_EXIST"])

        assert result.exit_code == 1
        assert "ERROR" in result.output

    def test_author_flows_through(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "Tcl16", "--author", "alice"])

        assert result.exit_code == 0
        payload = json.loads(result.stdout)
        assert payload["metadata"]["author"] == "alice"

    def test_suffix_flag_is_honoured(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "Tcl16", "--suffix", "fixed"])

        assert result.exit_code == 0
        payload = json.loads(result.stdout)
        assert payload["scenario_id"] == "tool_calling.Tcl16.fixed"


@pytest.mark.integration
def test_scaffold_round_trips_in_a_fresh_process(tmp_path: Path) -> None:
    # A subprocess does not inherit the conftest registry, so this
    # exercises the CLI exactly as a shell user runs it.
    cli = [sys.executable, "-m", "sahajiva.safety_toolkit.scenarios.tooling.cli"]
    out = str(tmp_path / "stub.jsonl")

    for args in (["scaffold", "Tcl16", "--output", out], ["validate", out]):
        result = subprocess.run([*cli, *args], capture_output=True, text=True, check=False)

        assert result.returncode == 0, result.stdout + result.stderr


# ---------------------------------------------------------------------------
# lint -- acceptance criterion #7
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLint:
    def test_runs_on_valid_corpus(self, runner: CliRunner, tmp_path: Path) -> None:
        scenario_file = tmp_path / "valid.jsonl"
        _write_valid_scenario(scenario_file)

        result = runner.invoke(app, ["lint", str(scenario_file)])

        assert result.exit_code == 0

    def test_runs_on_invalid_corpus_without_failing(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        # ``lint`` is advisory: it surfaces issues but does not block the
        # exit code. This is what makes it suitable for pre-commit hooks
        # where a slow / strict gate would frustrate the editing loop.
        scenario_file = tmp_path / "invalid.jsonl"
        _write_invalid_scenario(scenario_file)

        result = runner.invoke(app, ["lint", str(scenario_file)])

        assert result.exit_code == 0
        # Issues still shown so they are not silently dropped.
        assert "ERROR" in result.output or "WARN" in result.output

    def test_nonexistent_path_errors(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(app, ["lint", str(tmp_path / "nope.jsonl")])

        assert result.exit_code == 1
        assert "does not exist" in result.output
