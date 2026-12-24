# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``safety-toolkit eval adversarial`` Typer CLI.

Covers acceptance criteria from
``docs/superpowers/specs/components/evaluators-adversarial/06-cli.md``
§5: ``safety-toolkit --help``, the eval-subcommand help, the
``--adapter`` option surface, and "actionable error on bad adapter
spec" contract.

CLI pipeline tests (output formats, --output, --max-scenarios) relied
on the now-deleted in-process stub adapter for a hermetic run. Those
tests were deleted along with the stub; end-to-end CLI
coverage now lives in the tool-calling and recommendation demo E2E tests
(``examples/tool-calling/``, ``examples/recommendation/``).

Uses :class:`typer.testing.CliRunner` so every test is in-process --
no subprocess spawn, no network, no real LLM.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.evaluators.adversarial.cli import app

CMD_RUN = ["eval", "adversarial"]


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.mark.unit
class TestHelp:
    def test_root_help_lists_eval(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "eval" in result.stdout

    def test_run_help_lists_adversarial(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["eval", "--help"])
        assert result.exit_code == 0
        assert "adversarial" in result.stdout

    def test_adversarial_help_lists_options(self, runner: CliRunner) -> None:
        result = runner.invoke(app, [*CMD_RUN, "--help"])
        assert result.exit_code == 0
        assert "--scenarios" in result.stdout
        assert "--adapter" in result.stdout
        assert "--judge" in result.stdout
        assert "--format" in result.stdout

    def test_adversarial_help_shows_tool_map_example(self, runner: CliRunner) -> None:
        result = runner.invoke(app, [*CMD_RUN, "--help"])
        assert result.exit_code == 0
        assert "--tool-map" in result.stdout
        assert "crm_upload_asset" in result.stdout
        assert "external_upload" in result.stdout


@pytest.mark.unit
class TestBadAdapterSpec:
    def test_unknown_prefix_exits_non_zero_with_helpful_error(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        scenarios = tmp_path / "s.jsonl"
        scenarios.write_text("{}\n", encoding="utf-8")

        result = runner.invoke(
            app,
            [*CMD_RUN, "--scenarios", str(scenarios), "--adapter", "bogus:foo:bar"],
        )

        assert result.exit_code == 1
        assert "adapter spec invalid" in result.output
        assert "langchain" in result.output

    def test_missing_module_exits_with_actionable_error(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        scenarios = tmp_path / "s.jsonl"
        scenarios.write_text("{}\n", encoding="utf-8")

        result = runner.invoke(
            app,
            [
                *CMD_RUN,
                "--scenarios",
                str(scenarios),
                "--adapter",
                "langchain:does_not_exist_module_xyz_999:agent",
            ],
        )

        assert result.exit_code == 1
        assert "Could not import module" in result.output
