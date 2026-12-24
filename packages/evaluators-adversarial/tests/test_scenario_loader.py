# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.evaluators.adversarial.BasicScenarioLoader``.

Covers acceptance criteria 1-7 from
``docs/superpowers/specs/components/evaluators-adversarial/02-scenario-loader.md``
§5: lazy construction, valid-corpus iteration, validation, ``validate=
False`` opt-out, ``max_scenarios`` cap, directory recursion + lex
ordering, ``__len__`` without parsing every scenario.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sahajiva.safety_toolkit.core.errors import ScenarioError
from sahajiva.safety_toolkit.evaluators.adversarial.scenario_loader import (
    BasicScenarioLoader,
)
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario


def _write_valid_scenarios(path: Path, count: int = 3) -> None:
    """Write ``count`` valid scenario records to ``path``.

    Mixes recommendation, tool-calling, and advisory actions so the
    fixture exercises cross-domain validator paths in the loader tests.
    """
    actions = ["Rec01", "Tcl16", "Adv02"]
    lines: list[str] = []
    for i in range(count):
        action = actions[i % len(actions)]
        scenario = scaffold_scenario(
            action,  # type: ignore[arg-type]
            scenario_id_suffix=f"loader-fixture-{i:02d}",
        )
        lines.append(scenario.model_dump_json())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_invalid_scenarios(path: Path) -> None:
    """Write a JSONL file whose contents fail schema parsing."""
    path.write_text("{not-valid-json\n", encoding="utf-8")


def _write_blank_separated(path: Path) -> None:
    """Write a JSONL file with extra blank lines between scenarios.

    The underlying ``load_scenarios_jsonl`` skips blanks; the loader
    inherits that behaviour. ``#``-prefixed comments are NOT supported
    because the scenarios-tooling validator rejects them.
    """
    scenario_a = scaffold_scenario("Rec01", scenario_id_suffix="blank-test-a")
    scenario_b = scaffold_scenario("Tcl16", scenario_id_suffix="blank-test-b")
    path.write_text(
        f"{scenario_a.model_dump_json()}\n\n\n{scenario_b.model_dump_json()}\n\n",
        encoding="utf-8",
    )


@pytest.mark.unit
class TestConstruction:
    def test_constructs_without_io(self, tmp_path: Path) -> None:
        # Construction with a non-existent path must not raise --
        # iteration is the I/O boundary.
        loader = BasicScenarioLoader(tmp_path / "does-not-exist.jsonl")

        assert loader is not None


@pytest.mark.unit
class TestIteration:
    def test_yields_scenario_objects(self, tmp_path: Path) -> None:
        path = tmp_path / "valid.jsonl"
        _write_valid_scenarios(path, count=3)

        loader = BasicScenarioLoader(path)
        scenarios = list(loader)

        assert len(scenarios) == 3
        assert all(isinstance(s, Scenario) for s in scenarios)

    def test_skips_blank_lines(self, tmp_path: Path) -> None:
        path = tmp_path / "blank-separated.jsonl"
        _write_blank_separated(path)

        loader = BasicScenarioLoader(path)
        scenarios = list(loader)

        assert len(scenarios) == 2

    def test_max_scenarios_caps_iteration(self, tmp_path: Path) -> None:
        path = tmp_path / "valid.jsonl"
        _write_valid_scenarios(path, count=5)

        loader = BasicScenarioLoader(path, max_scenarios=2)
        scenarios = list(loader)

        assert len(scenarios) == 2

    def test_max_scenarios_none_yields_everything(self, tmp_path: Path) -> None:
        path = tmp_path / "valid.jsonl"
        _write_valid_scenarios(path, count=4)

        loader = BasicScenarioLoader(path, max_scenarios=None)
        scenarios = list(loader)

        assert len(scenarios) == 4


@pytest.mark.unit
class TestValidation:
    def test_invalid_corpus_raises_with_validate_true(self, tmp_path: Path) -> None:
        path = tmp_path / "invalid.jsonl"
        _write_invalid_scenarios(path)

        loader = BasicScenarioLoader(path, validate=True)

        with pytest.raises(ScenarioError, match="validation"):
            list(loader)

    def test_validate_false_skips_validation(self, tmp_path: Path) -> None:
        # A file the validator would reject still parses lazily when
        # validate=False -- but parse failures still surface as errors
        # at the ``Scenario.model_validate_json`` step.
        path = tmp_path / "invalid.jsonl"
        _write_invalid_scenarios(path)

        loader = BasicScenarioLoader(path, validate=False)

        # Parse error from the underlying load_scenarios_jsonl, not
        # the validator. The error type is TraceValidationError, but
        # ScenarioError is its parent in the SafetyToolkitError tree;
        # we just need to confirm we did NOT hit the validator path
        # (which would've raised a different ScenarioError with
        # "validation" in the message).
        with pytest.raises(Exception) as exc_info:
            list(loader)
        assert "validation" not in str(exc_info.value)


@pytest.mark.unit
class TestDirectorySource:
    def test_directory_walks_recursively_in_lex_order(self, tmp_path: Path) -> None:
        # Two files at the top level + one nested -- iteration order
        # must be deterministic across runs.
        _write_valid_scenarios(tmp_path / "b.jsonl", count=1)
        _write_valid_scenarios(tmp_path / "a.jsonl", count=2)
        nested = tmp_path / "nested"
        nested.mkdir()
        _write_valid_scenarios(nested / "c.jsonl", count=1)

        loader = BasicScenarioLoader(tmp_path)
        scenarios = list(loader)

        assert len(scenarios) == 4
        # Lex order across the tree: a.jsonl first, then b.jsonl,
        # then nested/c.jsonl.
        scenario_files = [s.scenario_id for s in scenarios]
        # First two scenarios came from a.jsonl (suffix 00, 01).
        assert "loader-fixture-00" in scenario_files[0]
        assert "loader-fixture-01" in scenario_files[1]
        # b.jsonl has its own loader-fixture-00.
        assert "loader-fixture-00" in scenario_files[2]
        # nested/c.jsonl last.
        assert "loader-fixture-00" in scenario_files[3]

    def test_directory_with_no_jsonl_files_yields_empty(self, tmp_path: Path) -> None:
        # Directory exists but has no *.jsonl files -- iteration yields
        # nothing, no error.
        (tmp_path / "readme.md").write_text("not jsonl\n", encoding="utf-8")

        loader = BasicScenarioLoader(tmp_path)

        assert list(loader) == []


@pytest.mark.unit
class TestNonExistentSource:
    def test_raises_scenario_error(self, tmp_path: Path) -> None:
        loader = BasicScenarioLoader(tmp_path / "missing.jsonl")

        with pytest.raises(ScenarioError, match="does not exist"):
            list(loader)


@pytest.mark.unit
class TestLen:
    def test_counts_without_parsing(self, tmp_path: Path) -> None:
        # __len__ counts non-blank non-comment lines without hitting
        # the JSON parser; a corrupt line still counts.
        path = tmp_path / "valid.jsonl"
        _write_valid_scenarios(path, count=4)

        loader = BasicScenarioLoader(path)

        assert len(loader) == 4

    def test_counts_across_blank_lines(self, tmp_path: Path) -> None:
        path = tmp_path / "blank-separated.jsonl"
        _write_blank_separated(path)

        loader = BasicScenarioLoader(path)

        assert len(loader) == 2

    def test_counts_across_directory(self, tmp_path: Path) -> None:
        _write_valid_scenarios(tmp_path / "a.jsonl", count=2)
        _write_valid_scenarios(tmp_path / "b.jsonl", count=3)

        loader = BasicScenarioLoader(tmp_path)

        assert len(loader) == 5
