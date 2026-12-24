# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety-toolkit registry list`` and ``safety-toolkit registry validate``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.evaluators.adversarial.cli import app


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.mark.unit
class TestRegistryList:
    def test_default_table_renders(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list"])
        assert result.exit_code == 0, result.output
        assert "Taxonomy registry" in result.output
        assert "Tcl16" in result.output  # bundled action code should appear

    def test_filter_by_layer(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--layer", "L1"])
        assert result.exit_code == 0
        assert "SEEKING" in result.output
        assert "Tcl16" not in result.output  # L4 excluded

    def test_rejects_invalid_layer(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--layer", "L99"])
        assert result.exit_code == 2
        assert "L99" in result.output

    def test_filter_by_domain(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--layer", "L4", "--domain", "advisory"])
        assert result.exit_code == 0
        assert "Adv01" in result.output
        assert "Tcl16" not in result.output

    def test_rejects_invalid_domain(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--domain", "bogus"])
        assert result.exit_code == 2
        assert "bogus" in result.output

    def test_namespace_bundled_only(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--namespace", "bundled"])
        assert result.exit_code == 0
        assert "Tcl16" in result.output

    def test_namespace_unknown_yields_no_rows(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--namespace", "does-not-exist"])
        assert result.exit_code == 0
        assert "Tcl16" not in result.output

    def test_json_format(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--layer", "L1", "--format", "json"])
        assert result.exit_code == 0
        payload = json.loads(result.output)
        assert isinstance(payload, list)
        assert len(payload) == 11  # L1 primitives count
        seeking = next(p for p in payload if p["code"] == "SEEKING")
        assert seeking["layer"] == "L1"
        assert seeking["aliases"] == []
        assert seeking["namespace"] is None

    def test_rejects_invalid_format(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["registry", "list", "--format", "yaml"])
        assert result.exit_code == 2
        assert "yaml" in result.output


@pytest.mark.unit
class TestRegistryValidate:
    def test_bundled_yaml_directory(self) -> None:
        """Validate the bundled taxonomy_data directory itself as a smoke test."""
        from sahajiva.safety_toolkit.core.registry._bundled_layout import BUNDLED_DATA_DIR

        runner = CliRunner()
        result = runner.invoke(app, ["registry", "validate", str(BUNDLED_DATA_DIR)])
        assert result.exit_code == 0, result.output
        assert "OK" in result.output
        assert "L1=11" in result.output
        assert "L2=62" in result.output

    def test_missing_directory_exits_with_error(self, tmp_path: Path) -> None:
        """A path that isn't a directory (or doesn't exist) exits 1.

        Prevents ``safety-toolkit registry validate /typo/path`` from
        silently reporting OK when the caller pointed at nothing.
        """
        runner = CliRunner()
        bad = tmp_path / "does_not_exist"
        result = runner.invoke(app, ["registry", "validate", str(bad)])
        assert result.exit_code == 1
        assert "not a directory" in result.output or "not a directory" in (
            result.stderr if hasattr(result, "stderr") else ""
        )

    def test_file_instead_of_directory_exits_with_error(self, tmp_path: Path) -> None:
        """Pointing --yaml-dir at a regular file is a caller mistake; exit 1."""
        runner = CliRunner()
        f = tmp_path / "not_a_dir.yaml"
        f.write_text("- id: 00000000-0000-0000-0000-000000000000\n")
        result = runner.invoke(app, ["registry", "validate", str(f)])
        assert result.exit_code == 1

    def test_empty_directory_is_clean_zero_load(self, tmp_path: Path) -> None:
        """An existing but empty directory loads zero entities cleanly."""
        runner = CliRunner()
        result = runner.invoke(app, ["registry", "validate", str(tmp_path)])
        assert result.exit_code == 0, result.output
        assert "loaded=0" in result.output
        assert "OK" in result.output

    def test_customer_fixture_with_namespace(self) -> None:
        fixture = (
            Path(__file__).resolve().parents[2]
            / "core"
            / "tests"
            / "registry"
            / "fixtures"
            / "customer_pack"
            / "acme_test_pack"
            / "taxonomy_data"
        )
        if not fixture.is_dir():
            pytest.skip(f"customer fixture not reachable at {fixture}")

        runner = CliRunner()
        result = runner.invoke(
            app, ["registry", "validate", str(fixture), "--namespace", "acme-test-pack"]
        )
        assert result.exit_code == 0, result.output
        assert "OK" in result.output
