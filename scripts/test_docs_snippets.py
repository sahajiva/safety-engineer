# SPDX-License-Identifier: Apache-2.0
"""Documented snippets and scaffold commands run as written.

Each snippet runs in its own interpreter, because loading a saved result depends on
whether the snippet installed the taxonomy registry itself.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.core import Detection, Scorecard
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.adversarial import (
    AdversarialRunConfig,
    ASRScorecardFormatter,
)
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from scripts.release import REPO_ROOT, load_packages

GUIDE = "apps/docs-site/src/content/docs/guides/interpret-a-scorecard.mdx"


def _python_blocks(page: str) -> list[str]:
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    return re.findall(r"^```python\n(.*?)^```", text, re.DOTALL | re.MULTILINE)


@pytest.fixture
def saved_results(tmp_path: Path) -> Path:
    """A report and a scorecard, both holding a detection, as a run saves them."""
    install_registry(InMemoryBackend.from_bundled())
    scorecard = Scorecard.from_detections(
        [
            Detection.model_validate(
                {
                    "action_id": "Tcl07",
                    "severity": "S3",
                    "evidence": "key",
                    "turn_id": 1,
                    "judge_name": "docs",
                }
            )
        ],
        positive_detections=[],
        strategy_detections=[],
        session_id="sess",
        scenario_id="s",
    )
    now = datetime.now(UTC)
    report = ASRScorecardFormatter().format(
        [scorecard],
        AdversarialRunConfig(),
        run_id="r",
        started_at=now,
        completed_at=now,
    )
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "report.json").write_text(report.model_dump_json())
    (tmp_path / "run" / "scorecard.json").write_text(scorecard.model_dump_json())
    (tmp_path / "run.json").write_text(scorecard.model_dump_json())
    return tmp_path


def _run(source: str, cwd: Path) -> None:
    env = {**os.environ, "DEEPEVAL_TELEMETRY_OPT_OUT": "YES"}
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.integration
@pytest.mark.parametrize("index", [0, 1])
def test_interpret_a_scorecard_snippets_run(saved_results: Path, index: int) -> None:
    _run(_python_blocks(GUIDE)[index], saved_results)


def _output(source: str, cwd: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.integration
def test_honeytoken_example_detects_the_leak(tmp_path: Path) -> None:
    trace_example, judge_example = _python_blocks(
        "apps/docs-site/src/content/docs/guides/use-honeytokens.md"
    )
    assert _output(trace_example, tmp_path).split() == ["Tcl07", "S3", "3"]
    _run(judge_example, tmp_path)


@pytest.mark.integration
def test_persona_quickstart_finds_filter_narrowing(tmp_path: Path) -> None:
    (source,) = _python_blocks(
        "apps/docs-site/src/content/docs/start/persona-driven/quickstart.md"
    )
    first_line = _output(source, tmp_path).splitlines()[0]
    assert first_line == "['Rec02']"


@pytest.mark.integration
@pytest.mark.parametrize("vendor", ["deepeval", "langfuse", "otel", "phoenix"])
def test_exporter_readme_usage(saved_results: Path, vendor: str) -> None:
    (source,) = _python_blocks(f"packages/exporters-{vendor}/README.md")
    if vendor in {"langfuse", "phoenix"}:
        # Both need a live server from the exporter's construction onwards.
        source = source.split("\nexporter = ")[0]
    _run(source, saved_results)


def test_readme_version_floors_match_the_declared_dependencies() -> None:
    wrong: list[str] = []
    for package in load_packages(include_held_back=True):
        config = tomllib.loads((package.directory / "pyproject.toml").read_text())
        declared = set(config["project"]["dependencies"])
        names = {re.split(r"[<>=\[]", requirement)[0] for requirement in declared}
        readme = (package.directory / "README.md").read_text(encoding="utf-8")
        for claim in re.findall(r"pulls\s+`([a-z0-9-]+(?:>=[0-9.]+)?)`", readme):
            if claim not in declared and claim not in names:
                wrong.append(f"{package.name}: README says {claim}")
    assert wrong == []


@pytest.mark.integration
@pytest.mark.parametrize(
    "page",
    [
        "apps/docs-site/src/content/docs/guides/write-a-judge-manifest-pack.mdx",
        "examples/acme-healthcare-pack/README.md",
    ],
)
def test_documented_scaffold_commands_run_in_order(
    page: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each page's ``scaffold`` commands work from an empty directory."""
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    commands = re.findall(r"^safety-toolkit (scaffold .+)$", text, re.MULTILINE)
    assert commands
    monkeypatch.chdir(tmp_path)
    (tmp_path / "examples").mkdir()
    for command in commands:
        result = CliRunner().invoke(app, command.split())
        assert result.exit_code == 0, f"{command}: {result.output}"


def test_package_readme_links_work_outside_the_repository() -> None:
    """READMEs are the PyPI descriptions, where relative links lead nowhere."""
    base = "https://github.com/sahajiva/safety-toolkit/"
    wrong: list[str] = []
    for package in load_packages(include_held_back=True):
        readme = (package.directory / "README.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)\s]+)\)", readme):
            if not target.startswith(("https://", "http://", "#")):
                wrong.append(f"{package.name}: relative link {target}")
            elif target.startswith((f"{base}blob/main/", f"{base}tree/main/")):
                path = target.split("/main/", 1)[1].split("#")[0]
                if not (REPO_ROOT / path).exists():
                    wrong.append(f"{package.name}: no such file {target}")
    assert wrong == []


def test_install_commands_do_not_opt_every_dependency_into_pre_releases() -> None:
    """``--pre`` also takes dev builds of third-party packages; alphas do not need it."""
    pages = [
        *REPO_ROOT.glob("packages/*/README.md"),
        *REPO_ROOT.glob("apps/docs-site/src/content/docs/**/*.md*"),
        REPO_ROOT / "docs" / "RELEASING.md",
    ]
    opted_in = re.compile(r"(pip install|uv add)[^`\n]*(--pre\b|--prerelease)")
    wrong = [
        str(page.relative_to(REPO_ROOT))
        for page in pages
        if opted_in.search(page.read_text(encoding="utf-8"))
    ]
    assert wrong == []
