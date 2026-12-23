# SPDX-License-Identifier: Apache-2.0
"""Tests for the deploy workflows' triggers and missing-secret gate."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"

MCP = "deploy-docs-mcp.yml"
SITE = "deploy-docs-site.yml"
LANDING = "deploy-site.yml"
FLY = "FLY_API_TOKEN"
CF_TOKEN = "CLOUDFLARE_API_TOKEN"
CF_ACCOUNT = "CLOUDFLARE_ACCOUNT_ID"
WEBHOOK = "DOCS_MCP_WEBHOOK_SECRET"


def load(workflow: str) -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))


def run_gate(workflow: str, configured: set[str], tmp_path: Path) -> tuple[str, str]:
    """Run the gate step's shell as Actions does; return (outputs, log)."""
    (step,) = load(workflow)["jobs"]["secrets-check"]["steps"]
    output = tmp_path / "github_output"
    env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output)}
    for name, expression in step["env"].items():
        match = re.fullmatch(r"\$\{\{ secrets\.(\w+) \}\}", expression)
        assert match, expression
        env[name] = "dummy-value" if match[1] in configured else ""
    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    log = result.stdout + result.stderr
    assert "dummy-value" not in log
    return output.read_text(encoding="utf-8"), log


@pytest.mark.parametrize("workflow", [MCP, SITE, LANDING])
def test_deploys_are_manual_only(workflow: str) -> None:
    # YAML 1.1 reads the ``on:`` key as the boolean True.
    assert load(workflow)[True] == {"workflow_dispatch": None}


def _as_list(needs: str | list[str]) -> list[str]:
    return [needs] if isinstance(needs, str) else needs


@pytest.mark.parametrize("workflow", [SITE, LANDING])
def test_site_is_built_even_without_secrets(workflow: str) -> None:
    jobs = load(workflow)["jobs"]
    assert "needs" not in jobs["build"]
    assert "if" not in jobs["build"]
    assert "build" in _as_list(jobs["deploy"]["needs"])


@pytest.mark.parametrize("workflow", [SITE, LANDING])
def test_site_deploys_what_the_build_job_made(workflow: str) -> None:
    steps = load(workflow)["jobs"]["deploy"]["steps"]
    assert not [s for s in steps if "pnpm" in str(s.get("run", ""))]
    assert [
        s
        for s in steps
        if str(s.get("uses", "")).startswith("actions/download-artifact")
    ]


@pytest.mark.parametrize("workflow", [MCP, SITE, LANDING])
def test_deploy_job_waits_for_the_gate(workflow: str) -> None:
    deploy = load(workflow)["jobs"]["deploy"]
    assert "secrets-check" in _as_list(deploy["needs"])
    assert deploy["if"] == "needs.secrets-check.outputs.ready == 'true'"


@pytest.mark.parametrize("workflow", [MCP, SITE, LANDING])
def test_gate_covers_every_secret_the_workflow_uses(workflow: str) -> None:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    (step,) = load(workflow)["jobs"]["secrets-check"]["steps"]
    checked = set(re.findall(r"secrets\.(\w+)", str(step["env"])))
    assert checked == set(re.findall(r"secrets\.(\w+)", text))


@pytest.mark.parametrize(
    ("workflow", "configured", "ready", "level", "named"),
    [
        (MCP, set[str](), "false", "notice", [FLY]),
        (MCP, {FLY}, "true", None, []),
        (SITE, set[str](), "false", "notice", [CF_TOKEN, CF_ACCOUNT]),
        (SITE, {CF_TOKEN}, "false", "warning", [CF_ACCOUNT]),
        (SITE, {CF_ACCOUNT}, "false", "warning", [CF_TOKEN]),
        (SITE, {WEBHOOK}, "false", "warning", [CF_TOKEN, CF_ACCOUNT]),
        (SITE, {CF_TOKEN, CF_ACCOUNT}, "true", "warning", [WEBHOOK]),
        (SITE, {CF_TOKEN, CF_ACCOUNT, WEBHOOK}, "true", None, []),
        (LANDING, set[str](), "false", "notice", [CF_TOKEN, CF_ACCOUNT]),
        (LANDING, {CF_TOKEN}, "false", "warning", [CF_ACCOUNT]),
        (LANDING, {CF_ACCOUNT}, "false", "warning", [CF_TOKEN]),
        (LANDING, {CF_TOKEN, CF_ACCOUNT}, "true", None, []),
    ],
)
def test_gate_deploys_only_with_the_required_secrets(
    workflow: str,
    configured: set[str],
    ready: str,
    level: str | None,
    named: list[str],
    tmp_path: Path,
) -> None:
    outputs, log = run_gate(workflow, configured, tmp_path)
    assert outputs == f"ready={ready}\n"
    if level is None:
        assert log == ""
        return
    assert log.startswith(f"::{level} ")
    assert [name for name in named if name not in log] == []


def test_landing_site_uses_its_own_pages_project() -> None:
    steps = load(LANDING)["jobs"]["deploy"]["steps"]
    commands = " ".join(str(step.get("with", {}).get("command", "")) for step in steps)
    assert "--project-name=sahajiva-site" in commands
    assert "apps/site/dist" in commands
