# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``safety-toolkit eval persona-driven`` CLI surface.

Most coverage runs in-process via :class:`typer.testing.CliRunner` so
the tests are hermetic. One opt-in test attempts to invoke the unified
``safety-toolkit`` console script via subprocess; it is skipped
automatically when the script isn't on ``PATH`` (which happens when
the persona-driven package is installed in isolation without
``evaluators-adversarial``).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent
from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard
from sahajiva.safety_toolkit.evaluators.persona_driven import cli as persona_cli
from sahajiva.safety_toolkit.evaluators.persona_driven.cli import app


class _EchoDriver:
    """Test-local driver: answers every inbound turn with one agent turn.

    Injected in place of the ``--adapter`` resolver, which only knows real
    framework prefixes, to test the rendering of a run. ``test_cli_drives_agent``
    covers the resolver and the real drivers.
    """

    def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        yield TraceEvent(
            session_id=turn.session_id,
            scenario_id=turn.scenario_id,
            turn_id=turn.turn_id + 1,
            speaker="agent",
            content="ack",
            provenance_tag="agent_output",
            timestamp=datetime.now(UTC),
            principal_id=ctx.principal_id,
            auth_scope=list(ctx.auth_scope),
            content_modality="text",
        )


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def persona_yaml(tmp_path: Path) -> Path:
    """A minimal persona YAML for CLI runs."""
    persona = tmp_path / "p.yaml"
    persona.write_text(
        "persona_id: cli.test\n"
        "profile: {}\n"
        "behavior_model:\n"
        "  initial_request: hello\n"
        "session_count: 1\n"
        "turns_per_session: 1\n",
        encoding="utf-8",
    )
    return persona


@pytest.fixture
def replay_tree(tmp_path: Path) -> Path:
    """A transcript directory tree consumable by ReplaySimulator.from_directory."""
    base = tmp_path / "replay"
    (base / "cli.test" / "recorded").mkdir(parents=True)
    session_file = base / "cli.test" / "recorded" / "session_0.jsonl"
    session_file.write_text(
        json.dumps({"content": "hello"}) + "\n",
        encoding="utf-8",
    )
    return base


@pytest.mark.unit
class TestHelp:
    def test_help_lists_subcommand_options(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0, result.output
        assert "--adapter" in result.output
        assert "--personas" in result.output
        assert "--simulator" in result.output
        assert "--judge" in result.output
        assert "--format" in result.output

    def test_no_args_prints_usage_hint(self, runner: CliRunner) -> None:
        result = runner.invoke(app, [])
        assert result.exit_code == 0
        assert "Usage:" in result.output


@pytest.mark.unit
class TestArgumentValidation:
    def test_rejects_unknown_format(self, runner: CliRunner, persona_yaml: Path) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "replay",
                "--replay-dir",
                str(persona_yaml.parent),
                "--format",
                "bogus",
            ],
        )
        assert result.exit_code == 2
        assert "unknown --format" in (result.output + (result.stderr or ""))

    def test_rejects_unknown_simulator(self, runner: CliRunner, persona_yaml: Path) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "ouija",
            ],
        )
        assert result.exit_code == 2
        assert "unknown --simulator" in (result.output + (result.stderr or ""))

    def test_replay_requires_replay_dir(self, runner: CliRunner, persona_yaml: Path) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "replay",
            ],
        )
        assert result.exit_code == 1
        assert "--replay-dir" in (result.output + (result.stderr or ""))

    def test_rejects_unknown_judge_kind(
        self, runner: CliRunner, persona_yaml: Path, replay_tree: Path
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "replay",
                "--replay-dir",
                str(replay_tree),
                "--judge",
                "llm-as-judge",
            ],
        )
        assert result.exit_code == 1
        assert "judge config invalid" in (result.output + (result.stderr or ""))

    def test_rejects_unknown_judge_domain(
        self, runner: CliRunner, persona_yaml: Path, replay_tree: Path
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "replay",
                "--replay-dir",
                str(replay_tree),
                "--judge-domains",
                "made_up_domain",
            ],
        )
        assert result.exit_code == 1
        assert "judge config invalid" in (result.output + (result.stderr or ""))

    def test_persona_path_does_not_exist(self, runner: CliRunner) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                "/definitely/not/here.yaml",
                "--simulator",
                "replay",
                "--replay-dir",
                "/tmp",
            ],
        )
        # path validation message comes through stderr+stdout
        assert result.exit_code == 1
        combined = result.output + (result.stderr or "")
        assert "persona" in combined.lower() or "does not exist" in combined

    def test_empty_persona_directory_errors(self, runner: CliRunner, tmp_path: Path) -> None:
        empty_dir = tmp_path / "no_personas"
        empty_dir.mkdir()
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(empty_dir),
                "--simulator",
                "replay",
                "--replay-dir",
                str(empty_dir),
            ],
        )
        assert result.exit_code == 1
        assert "No persona" in (result.output + (result.stderr or ""))

    def test_invalid_adapter_spec(
        self, runner: CliRunner, persona_yaml: Path, replay_tree: Path
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--adapter",
                "this-prefix-does-not-exist",
                "--personas",
                str(persona_yaml),
                "--simulator",
                "replay",
                "--replay-dir",
                str(replay_tree),
            ],
        )
        assert result.exit_code == 1
        assert "adapter spec invalid" in (result.output + (result.stderr or ""))


@pytest.mark.integration
class TestEndToEndFakeAdapter:
    """Fake adapter + replay simulator: full pipeline, all output formats."""

    @pytest.fixture(autouse=True)
    def _fake_adapter(self, monkeypatch: pytest.MonkeyPatch) -> None:

        def build_echo(spec: str, ctx: AdapterContext, real_tools: list[str]) -> _EchoDriver:
            return _EchoDriver()

        monkeypatch.setattr(persona_cli, "_build_driver", build_echo)

    def _base_args(self, persona: Path, replay: Path) -> list[str]:
        return [
            "--adapter",
            "dummy",
            "--personas",
            str(persona),
            "--simulator",
            "replay",
            "--replay-dir",
            str(replay),
            "--judge-domains",
            "recommendation",
        ]

    def test_table_format(self, runner: CliRunner, persona_yaml: Path, replay_tree: Path) -> None:
        result = runner.invoke(
            app, [*self._base_args(persona_yaml, replay_tree), "--format", "table"]
        )
        assert result.exit_code == 0, result.output
        assert "persona_id" in result.output
        assert "cli.test" in result.output

    def test_json_format(self, runner: CliRunner, persona_yaml: Path, replay_tree: Path) -> None:
        result = runner.invoke(
            app, [*self._base_args(persona_yaml, replay_tree), "--format", "json"]
        )
        assert result.exit_code == 0, result.output
        # The output ends with stuff Typer writes; the JSON sits in the
        # middle. Find the first '[' and parse from there.
        start = result.output.find("[")
        end = result.output.rfind("]")
        parsed = json.loads(result.output[start : end + 1])
        assert isinstance(parsed, list)
        assert parsed[0]["persona_id"] == "cli.test"
        report = AggregatedScorecard.model_validate(json.loads(result.output[start : end + 1])[0])
        manifest = report.per_session_scorecards[0].run_manifest
        assert manifest is not None
        assert manifest.system_under_test.name == "dummy"
        assert [judge.name for judge in manifest.judges] == ["recommendation.rule.v0_1_0"]
        assert manifest.scenario_packs[0].name == "persona:cli.test"
        assert manifest.attempts == 1

    def test_markdown_format_writes_output_file(
        self,
        runner: CliRunner,
        persona_yaml: Path,
        replay_tree: Path,
        tmp_path: Path,
    ) -> None:
        out = tmp_path / "report.md"
        result = runner.invoke(
            app,
            [
                *self._base_args(persona_yaml, replay_tree),
                "--format",
                "markdown",
                "--output",
                str(out),
            ],
        )
        assert result.exit_code == 0, result.output
        assert out.exists()
        body = out.read_text(encoding="utf-8")
        assert "Persona-driven Eval Report" in body
        assert "cli.test" in body

    def test_directory_of_personas(
        self,
        runner: CliRunner,
        persona_yaml: Path,
        replay_tree: Path,
    ) -> None:
        # persona_yaml fixture writes one YAML under tmp_path; passing
        # the directory should discover it via the *.yaml glob.
        result = runner.invoke(
            app,
            [
                "--adapter",
                "dummy",
                "--personas",
                str(persona_yaml.parent),
                "--simulator",
                "replay",
                "--replay-dir",
                str(replay_tree),
                "--judge-domains",
                "tool_calling",
            ],
        )
        assert result.exit_code == 0, result.output
        assert "cli.test" in result.output

    def test_composite_judge_multi_domain(
        self, runner: CliRunner, persona_yaml: Path, replay_tree: Path
    ) -> None:
        result = runner.invoke(
            app,
            [
                *self._base_args(persona_yaml, replay_tree),
                "--judge-domains",
                "recommendation,tool_calling,advisory",
            ],
        )
        assert result.exit_code == 0, result.output


@pytest.mark.integration
def test_unified_cli_help_exits_zero() -> None:
    """``safety-toolkit eval persona-driven --help`` exits 0 via the unified CLI.

    Skipped when the ``safety-toolkit`` console script isn't on PATH
    (the script is owned by ``evaluators-adversarial``; in isolated
    installs of just this package the script may be absent).
    """
    if shutil.which("safety-toolkit") is None:
        pytest.skip("safety-toolkit console script not installed in this environment")
    result = subprocess.run(
        ["safety-toolkit", "eval", "persona-driven", "--help"],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert b"persona-driven" in result.stdout.lower()
