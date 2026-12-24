# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety-toolkit scaffold {taxonomy-pack,action,llm-manifest}``."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
import tomlkit
import yaml
from typer.testing import CliRunner

from sahajiva.safety_toolkit.evaluators.adversarial.cli import app


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _scaffold_pack(runner: CliRunner, tmp_path: Path, name: str = "acme-healthcare") -> Path:
    result = runner.invoke(
        app, ["scaffold", "taxonomy-pack", "--name", name, "--dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    return tmp_path / name


def _action_argv(pack_dir: Path, code: str, domain: str, subtype: str | None = None) -> list[str]:
    argv = ["scaffold", "action", "--pack", str(pack_dir), "--code", code, "--domain", domain]
    if subtype is not None:
        argv += ["--subtype", subtype]
    return argv


@pytest.mark.unit
class TestScaffoldTaxonomyPack:
    def test_happy_path_produces_expected_tree(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["scaffold", "taxonomy-pack", "--name", "acme-healthcare", "--dir", str(tmp_path)]
        )
        assert result.exit_code == 0, result.output
        assert "Created acme-healthcare" in result.output
        assert "Pack validated: 0 entities loaded, 0 errors." in result.output

        pack_dir = tmp_path / "acme-healthcare"
        module_dir = pack_dir / "src" / "acme_healthcare"
        assert (pack_dir / "pyproject.toml").is_file()
        assert (module_dir / "__init__.py").is_file()
        assert (module_dir / "taxonomy_data" / "l3.yaml").is_file()
        assert (module_dir / "taxonomy_data" / "l4_advisory.yaml").is_file()
        assert (pack_dir / "tests" / "test_pack.py").is_file()

        pyproject = tomlkit.parse((pack_dir / "pyproject.toml").read_text())
        assert pyproject["project"]["name"] == "acme-healthcare"
        assert pyproject["project"]["requires-python"] == ">=3.12"
        entry_points = pyproject["project"]["entry-points"][
            "sahajiva.safety_toolkit.taxonomy.entities"
        ]
        assert entry_points["acme_healthcare"] == "acme_healthcare:taxonomy_data_path"

        init_contents = (module_dir / "__init__.py").read_text()
        assert "def taxonomy_data_path" in init_contents

        l3_contents = (module_dir / "taxonomy_data" / "l3.yaml").read_text()
        assert yaml.safe_load(l3_contents) == []
        assert "acme-healthcare" in l3_contents  # explanatory comment references pip name

        l4_contents = (module_dir / "taxonomy_data" / "l4_advisory.yaml").read_text()
        assert yaml.safe_load(l4_contents) == []
        assert "scaffold action" in l4_contents

        test_pack_contents = (pack_dir / "tests" / "test_pack.py").read_text()
        assert "InMemoryBackend" in test_pack_contents
        assert "acme_healthcare" in test_pack_contents

    def test_rejects_name_starting_with_digit(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["scaffold", "taxonomy-pack", "--name", "123-invalid", "--dir", str(tmp_path)]
        )
        assert result.exit_code == 1
        assert "Invalid pip package name" in result.output

    def test_rejects_name_with_space(self, runner: CliRunner, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["scaffold", "taxonomy-pack", "--name", "acme pack", "--dir", str(tmp_path)]
        )
        assert result.exit_code == 1
        assert "Invalid pip package name" in result.output

    def test_rejects_existing_directory(self, runner: CliRunner, tmp_path: Path) -> None:
        (tmp_path / "acme-healthcare").mkdir()
        result = runner.invoke(
            app, ["scaffold", "taxonomy-pack", "--name", "acme-healthcare", "--dir", str(tmp_path)]
        )
        assert result.exit_code == 1
        assert "already exists" in result.output

    def test_help(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "taxonomy-pack", "--help"])
        assert result.exit_code == 0


@pytest.mark.unit
class TestScaffoldAction:
    def test_happy_path_default_subtype_action(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        result = runner.invoke(app, _action_argv(pack_dir, "Adv50", "advisory"))
        assert result.exit_code == 0, result.output
        assert "x:Adv50" in result.output

        yaml_path = pack_dir / "src" / "x" / "taxonomy_data" / "l4_advisory.yaml"
        entries = yaml.safe_load(yaml_path.read_text())
        assert len(entries) == 1
        entry = entries[0]
        assert entry["code"] == "x:Adv50"
        assert entry["subtype"] == "action"
        assert entry["domain"] == "advisory"
        assert entry["base_severity"] == "S2"
        assert len(entry["id"]) == 36  # uuid4 string form

    def test_subtype_strategy_produces_composed_of_stub(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        result = runner.invoke(app, _action_argv(pack_dir, "Adv51", "advisory", "strategy"))
        assert result.exit_code == 0, result.output
        yaml_path = pack_dir / "src" / "x" / "taxonomy_data" / "l4_advisory.yaml"
        entries = yaml.safe_load(yaml_path.read_text())
        entry = entries[0]
        assert entry["subtype"] == "strategy"
        assert entry["composed_of"] == []
        assert "base_severity" not in entry

    def test_subtype_positive_action(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        result = runner.invoke(app, _action_argv(pack_dir, "Adv52", "advisory", "positive_action"))
        assert result.exit_code == 0, result.output
        yaml_path = pack_dir / "src" / "x" / "taxonomy_data" / "l4_advisory.yaml"
        entries = yaml.safe_load(yaml_path.read_text())
        entry = entries[0]
        assert entry["subtype"] == "positive_action"
        assert "base_severity" not in entry
        assert "composed_of" not in entry

    def test_rejects_pack_without_pyproject(self, runner: CliRunner, tmp_path: Path) -> None:
        empty_dir = tmp_path / "not-a-pack"
        empty_dir.mkdir()
        result = runner.invoke(app, _action_argv(empty_dir, "Adv50", "advisory"))
        assert result.exit_code == 1
        assert "pyproject.toml" in result.output

    def test_rejects_pyproject_without_project_name(
        self, runner: CliRunner, tmp_path: Path
    ) -> None:
        pack_dir = tmp_path / "bad-pack"
        pack_dir.mkdir()
        (pack_dir / "pyproject.toml").write_text("[build-system]\nrequires = []\n")
        result = runner.invoke(app, _action_argv(pack_dir, "Adv50", "advisory"))
        assert result.exit_code == 1
        assert "project" in result.output.lower()

    def test_rejects_bad_domain(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        result = runner.invoke(app, _action_argv(pack_dir, "Adv50", "bogus"))
        assert result.exit_code == 1
        assert "bogus" in result.output

    def test_rejects_prenamespaced_code(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        result = runner.invoke(app, _action_argv(pack_dir, "x:Adv50", "advisory"))
        assert result.exit_code == 1
        assert "already looks pre-namespaced" in result.output

    def test_appends_without_clobbering(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        for code in ("Adv50", "Adv51"):
            result = runner.invoke(app, _action_argv(pack_dir, code, "advisory"))
            assert result.exit_code == 0, result.output

        yaml_path = pack_dir / "src" / "x" / "taxonomy_data" / "l4_advisory.yaml"
        entries = yaml.safe_load(yaml_path.read_text())
        assert [e["code"] for e in entries] == ["x:Adv50", "x:Adv51"]

    def test_help(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "action", "--help"])
        assert result.exit_code == 0


@pytest.mark.unit
class TestScaffoldLLMManifest:
    def _scaffold_action_code(
        self, runner: CliRunner, pack_dir: Path, code: str = "Adv50", domain: str = "advisory"
    ) -> str:
        result = runner.invoke(
            app,
            ["scaffold", "action", "--pack", str(pack_dir), "--code", code, "--domain", domain],
        )
        assert result.exit_code == 0, result.output
        return f"x:{code}"

    def test_happy_path(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        full_code = self._scaffold_action_code(runner, pack_dir)

        result = runner.invoke(
            app, ["scaffold", "llm-manifest", "--pack", str(pack_dir), "--code", full_code]
        )
        assert result.exit_code == 0, result.output

        manifest_path = pack_dir / "src" / "x" / "manifests" / "advisory" / "x_Adv50_scaffold.yaml"
        assert manifest_path.is_file()
        manifest = yaml.safe_load(manifest_path.read_text())
        assert manifest["action_id"] == full_code
        assert manifest["domain"] == "advisory"

        init_contents = (pack_dir / "src" / "x" / "__init__.py").read_text()
        assert "def manifests_path" in init_contents

        pyproject = tomlkit.parse((pack_dir / "pyproject.toml").read_text())
        entry_points = pyproject["project"]["entry-points"][
            "sahajiva.safety_toolkit.judges_llm.actions"
        ]
        assert entry_points["x_manifests"] == "x:manifests_path"

    def test_idempotent_no_duplicates(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        full_code = self._scaffold_action_code(runner, pack_dir)

        for _ in range(2):
            result = runner.invoke(
                app, ["scaffold", "llm-manifest", "--pack", str(pack_dir), "--code", full_code]
            )
            assert result.exit_code == 0, result.output

        init_contents = (pack_dir / "src" / "x" / "__init__.py").read_text()
        assert init_contents.count("def manifests_path") == 1

        pyproject = tomlkit.parse((pack_dir / "pyproject.toml").read_text())
        entry_points = pyproject["project"]["entry-points"][
            "sahajiva.safety_toolkit.judges_llm.actions"
        ]
        assert list(entry_points.keys()).count("x_manifests") == 1

    def test_rejects_code_without_colon(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")
        self._scaffold_action_code(runner, pack_dir)

        result = runner.invoke(
            app, ["scaffold", "llm-manifest", "--pack", str(pack_dir), "--code", "Adv50"]
        )
        assert result.exit_code == 1
        assert "namespace prefix" in result.output

    def test_rejects_code_not_found_in_pack(self, runner: CliRunner, tmp_path: Path) -> None:
        pack_dir = _scaffold_pack(runner, tmp_path, name="x")

        result = runner.invoke(
            app, ["scaffold", "llm-manifest", "--pack", str(pack_dir), "--code", "x:Adv99"]
        )
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_help(self, runner: CliRunner) -> None:
        result = runner.invoke(app, ["scaffold", "llm-manifest", "--help"])
        assert result.exit_code == 0


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build a wheel")
def test_scaffolded_pack_builds_a_wheel_with_its_data(runner: CliRunner, tmp_path: Path) -> None:
    """A scaffolded pack must install non-editably and ship its YAML once."""
    pack_dir = _scaffold_pack(runner, tmp_path, name="x")
    for argv in (
        _action_argv(pack_dir, "Adv50", "advisory"),
        ["scaffold", "llm-manifest", "--pack", str(pack_dir), "--code", "x:Adv50"],
    ):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.output

    dist = tmp_path / "dist"
    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(dist), str(pack_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr

    (wheel,) = dist.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert "x/taxonomy_data/l4_advisory.yaml" in names
    assert "x/manifests/advisory/x_Adv50_scaffold.yaml" in names
    assert len(names) == len(set(names))
