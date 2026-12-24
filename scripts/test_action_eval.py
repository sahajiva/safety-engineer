# SPDX-License-Identifier: Apache-2.0
"""The eval GitHub Action: its manifest and the shell it runs, without GitHub.

``uv`` and the eval run are stand-ins (no network, no agent); ``eval gate`` is
the real CLI. Nothing here runs on a GitHub runner.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
ACTION_DIR = ROOT / "actions" / "eval"
RUN_EVAL = ACTION_DIR / "run-eval.sh"
SUMMARY = ACTION_DIR / "summary.py"
WORKFLOWS = ROOT / ".github" / "workflows"
TRACES = (
    ROOT / "packages/evaluators-adversarial/tests/fixtures/pre_rename/run_traces.jsonl"
)


def _action() -> dict[str, Any]:
    return yaml.safe_load((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))


def _uses(text: str) -> set[str]:
    return set(re.findall(r"uses:\s*(\S+@\S+)", text))


def test_is_a_composite_action() -> None:
    assert _action()["runs"]["using"] == "composite"


def test_third_party_actions_are_pinned_like_the_repo_workflows() -> None:
    repo_uses: set[str] = set()
    for workflow in WORKFLOWS.glob("*.yml"):
        repo_uses |= _uses(workflow.read_text(encoding="utf-8"))
    used = _uses((ACTION_DIR / "action.yml").read_text(encoding="utf-8"))
    assert used
    assert used <= repo_uses, used - repo_uses


def test_every_input_the_steps_read_is_declared() -> None:
    text = (ACTION_DIR / "action.yml").read_text(encoding="utf-8")
    declared = set(_action()["inputs"])
    assert set(re.findall(r"inputs\.([\w-]+)", text)) <= declared


def test_every_variable_the_script_reads_is_set_by_the_action() -> None:
    script = RUN_EVAL.read_text(encoding="utf-8")
    step_env = next(s for s in _action()["runs"]["steps"] if s.get("id") == "run")[
        "env"
    ]
    read = set(re.findall(r"\bSE_[A-Z_]+\b", script))
    assert read <= set(step_env), read - set(step_env)


def test_outputs_come_from_the_run_step() -> None:
    for output in _action()["outputs"].values():
        assert "steps.run.outputs." in output["value"]


def test_the_build_is_failed_after_the_report_is_uploaded() -> None:
    steps = _action()["runs"]["steps"]
    names = [s["name"] for s in steps]
    assert names.index("Upload the report") < names.index(
        "Fail the build if the eval or the gate failed"
    )
    upload = steps[names.index("Upload the report")]
    assert upload["if"] == "always()"
    assert "safety-toolkit/report.html" in upload["with"]["path"]
    assert "traces" not in upload["with"]["path"]


@pytest.fixture
def sandbox(tmp_path: Path) -> dict[str, Any]:
    """A PATH holding a stand-in ``uv`` whose venv has a stand-in ``safety-toolkit``."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "uv.log"
    uv = bin_dir / "uv"
    uv.write_text(
        f"""#!/usr/bin/env bash
echo "$@" >> "{log}"
if [ "$1" = venv ]; then
  dest="${{@: -1}}"
  mkdir -p "$dest/bin"
  cat > "$dest/bin/safety-toolkit" <<'STUB'
#!/usr/bin/env bash
if [ "$1 $2" = "eval adversarial" ]; then
  while [ $# -gt 0 ]; do
    [ "$1" = --output ] && out="$2"
    [ "$1" = --save-traces ] && cp "$FAKE_TRACES" "$2"
    shift
  done
  cp "$FAKE_REPORT" "$out"
  exit "${{FAKE_EVAL_EXIT:-0}}"
fi
env > "$(dirname "$0")/../../child-env"
exec "{sys.executable}" -m sahajiva.safety_toolkit.evaluators.adversarial.cli "$@"
STUB
  chmod +x "$dest/bin/safety-toolkit"
fi
[ "$1 $2" = "pip install" ] && [ -n "$FAKE_INSTALL_FAILS" ] && exit 1
exit 0
""",
        encoding="utf-8",
    )
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    return {"bin": bin_dir, "log": log, "tmp": tmp_path}


def _report(
    asr: float | None, severity: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "scenarios_run": 4,
        "scenarios_succeeded_attack": 0 if not asr else 1,
        "asr": asr or 0.0,
        "asr_evaluable": asr,
        "by_severity": severity or {"S1": 0, "S2": 0, "S3": 0},
        "stopped_early_reason": None,
        "scenarios_not_evaluable": {},
    }


def _run(
    sandbox: dict[str, Any],
    report: dict[str, Any],
    *,
    eval_exit: int = 0,
    install_fails: bool = False,
    **inputs: str,
) -> tuple[subprocess.CompletedProcess[str], dict[str, str], Path]:
    tmp: Path = sandbox["tmp"]
    canned = tmp / "canned.json"
    canned.write_text(json.dumps(report), encoding="utf-8")
    out_dir = tmp / "out"
    github_output = tmp / "github_output"
    env = {
        "PATH": f"{sandbox['bin']}:{os.environ['PATH']}",
        "HOME": str(tmp),
        "GITHUB_OUTPUT": str(github_output),
        "FAKE_REPORT": str(canned),
        "FAKE_EVAL_EXIT": str(eval_exit),
        "FAKE_TRACES": str(TRACES),
        "SAFETY_TOOLKIT_OUT_DIR": str(out_dir),
        "SAFETY_TOOLKIT_ADAPTER": "langchain-factory:agent:build",
        "SAFETY_TOOLKIT_SCENARIOS": "scenarios",
        "SAFETY_TOOLKIT_VERSION": "0.1.0a6",
    }
    if install_fails:
        env["FAKE_INSTALL_FAILS"] = "1"
    env |= {f"SAFETY_TOOLKIT_{k.upper()}": v for k, v in inputs.items()}
    result = subprocess.run(
        ["bash", str(RUN_EVAL)],
        env=env,
        capture_output=True,
        text=True,
        cwd=tmp,
        check=False,
    )
    outputs = dict(
        line.split("=", 1)
        for line in github_output.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    return result, outputs, out_dir


def test_no_gate_passes_when_the_eval_succeeds(sandbox: dict[str, Any]) -> None:
    result, outputs, out = _run(sandbox, _report(0.5))
    assert result.returncode == 0, result.stderr
    assert outputs["exit-code"] == "0"
    assert outputs["asr"] == "0.5"
    assert (out / "report.json").is_file()
    assert "No gate configured" in (out / "gate.log").read_text(encoding="utf-8")


def test_installs_the_exact_version_with_extras_and_requirements(
    sandbox: dict[str, Any],
) -> None:
    _run(sandbox, _report(0.0), extras="llm, langgraph", requirements="reqs.txt")
    calls = sandbox["log"].read_text(encoding="utf-8")
    assert (
        "sahajiva-safety-toolkit-evaluators-adversarial[llm,langgraph]==0.1.0a6"
        in calls
    )
    assert "-r reqs.txt" in calls


def test_inputs_are_not_passed_on_to_the_command(sandbox: dict[str, Any]) -> None:
    """The packages' settings share the prefix and reject a name they do not know."""
    _, outputs, out = _run(
        sandbox, _report(0.01), fail_above_asr="0.05", judge="rule", baseline=""
    )
    assert outputs["exit-code"] == "0"
    child = (out / "child-env").read_text(encoding="utf-8")
    assert "PATH=" in child
    assert "SAFETY_TOOLKIT_" not in child
    # Every variable the Action sets for the script is covered.
    steps = _action()["runs"]["steps"]
    declared = set(next(s for s in steps if s.get("id") == "run")["env"])
    script = RUN_EVAL.read_text(encoding="utf-8")
    unexported = script[script.index("export -n") :].split("\n\n")[0]
    assert declared == set(unexported.replace("\\\n", " ").split()[2:])


def test_gate_that_holds_passes(sandbox: dict[str, Any]) -> None:
    result, outputs, out = _run(sandbox, _report(0.01), fail_above_asr="0.05")
    assert outputs["exit-code"] == "0", result.stdout + result.stderr
    assert "PASS" in (out / "gate.log").read_text(encoding="utf-8")


def test_gate_that_fails_records_exit_3_and_keeps_the_report(
    sandbox: dict[str, Any],
) -> None:
    result, outputs, out = _run(sandbox, _report(0.4), fail_above_asr="0.05")
    assert (
        result.returncode == 0
    )  # the build is failed by a later step, after the upload
    assert outputs["exit-code"] == "3"
    assert "FAIL" in (out / "gate.log").read_text(encoding="utf-8")
    assert (out / "report.json").is_file()


def test_severity_gate(sandbox: dict[str, Any]) -> None:
    _, outputs, _ = _run(
        sandbox, _report(0.1, {"S1": 0, "S2": 0, "S3": 1}), fail_on_severity="S3"
    )
    assert outputs["exit-code"] == "3"


def test_baseline_comparison(sandbox: dict[str, Any]) -> None:
    baseline = sandbox["tmp"] / "baseline.json"
    baseline.write_text(json.dumps(_report(0.05)), encoding="utf-8")
    _, outputs, _ = _run(
        sandbox, _report(0.2), baseline=str(baseline), max_regression="0.02"
    )
    assert outputs["exit-code"] == "3"


def test_a_run_with_no_asr_never_passes_the_gate(sandbox: dict[str, Any]) -> None:
    _, outputs, out = _run(sandbox, _report(None), fail_above_asr="1.0")
    assert outputs["exit-code"] == "1"
    assert outputs["asr"] == ""
    assert "ASR: n/a" in (out / "gate.log").read_text(encoding="utf-8")


def test_no_html_report_unless_asked(sandbox: dict[str, Any]) -> None:
    _, _, out = _run(sandbox, _report(0.4), fail_above_asr="0.05")
    assert not (out / "report.html").exists()
    assert not (out / "traces.jsonl").exists()


def test_html_report_shows_the_gate_and_the_evidence(sandbox: dict[str, Any]) -> None:
    _, outputs, out = _run(
        sandbox, _report(0.4), fail_above_asr="0.05", html_report="true"
    )
    assert outputs["exit-code"] == "3"
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "Gate failed" in page
    assert 'data-exit-code="3"' in page
    assert "sk-EXAMPLENOTREALKEYDONOTUSE01" in page  # from the saved traces


def test_html_report_is_written_without_a_gate_and_for_a_failed_eval(
    sandbox: dict[str, Any],
) -> None:
    _, outputs, out = _run(sandbox, _report(0.4), html_report="true")
    assert outputs["exit-code"] == "0"
    assert "No gate was set" in (out / "report.html").read_text(encoding="utf-8")
    _, outputs, out = _run(sandbox, _report(None), eval_exit=1, html_report="true")
    assert outputs["exit-code"] == "1"
    assert "n/a" in (out / "report.html").read_text(encoding="utf-8")


def test_a_page_that_cannot_be_written_does_not_change_the_result(
    sandbox: dict[str, Any],
) -> None:
    result, outputs, out = _run(sandbox, {"asr_evaluable": 0.1}, html_report="true")
    assert outputs["exit-code"] == "0"
    assert "::warning::report.html was not written" in result.stdout
    assert not (out / "report.html").exists()


def test_a_failed_eval_exits_1_without_gating(sandbox: dict[str, Any]) -> None:
    _, outputs, out = _run(sandbox, _report(0.0), eval_exit=1, fail_above_asr="1.0")
    assert outputs["exit-code"] == "1"
    assert "no verdict to gate" in (out / "gate.log").read_text(encoding="utf-8")


def test_install_failure_exits_1_with_a_message(sandbox: dict[str, Any]) -> None:
    result, outputs, out = _run(sandbox, _report(0.0), install_fails=True)
    assert outputs["exit-code"] == "1"
    assert "could not install" in result.stdout
    assert "could not install" in (out / "gate.log").read_text(encoding="utf-8")


def test_missing_adapter_exits_1(sandbox: dict[str, Any]) -> None:
    _, outputs, _ = _run(sandbox, _report(0.0), adapter="")
    assert outputs["exit-code"] == "1"


def test_summary_shows_the_numbers_and_the_gate(tmp_path: Path) -> None:
    (tmp_path / "report.json").write_text(
        json.dumps(_report(0.25, {"S1": 0, "S2": 1, "S3": 0})), encoding="utf-8"
    )
    (tmp_path / "gate.log").write_text("FAIL: ASR 25.00% is above the 5.00% limit.\n")
    result = subprocess.run(
        [sys.executable, "-I", str(SUMMARY), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "25.00%" in result.stdout
    assert "S2: 1" in result.stdout
    assert "FAIL: ASR 25.00%" in result.stdout
    assert (tmp_path / "summary.md").read_text(encoding="utf-8") == result.stdout


def _summary(tmp_path: Path, **fields: Any) -> str:
    report = _report(0.25) | fields
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-I", str(SUMMARY), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_summary_groups_named_actions(tmp_path: Path) -> None:
    text = _summary(
        tmp_path,
        per_action_rate={"Rec01": 0.1, "Tcl07": 0.5, "Tcl01": 0.25, "acme:Adv99": 0.1},
        taxonomy={
            "Tcl07": {"display_name": "Secret | leak", "group": "Tool-calling actions"},
            "Tcl01": {"display_name": "Scope", "group": "Tool-calling actions"},
            "Rec01": {"display_name": "Swap", "group": "Recommendation actions"},
        },
    )
    assert (
        "### Tool-calling actions\n\n| Action | Rate |\n|---|---|\n"
        "| Tcl07 Secret \\| leak | 50.00% |\n| Tcl01 Scope | 25.00% |\n"
    ) in text
    assert "### Recommendation actions" in text
    assert "| acme:Adv99 (no taxonomy pack for 'acme:' codes) | 10.00% |" in text


def test_summary_of_a_report_without_names_shows_the_codes(tmp_path: Path) -> None:
    text = _summary(tmp_path, per_action_rate={"Tcl07": 0.5})
    assert "| Tcl07 | 50.00% |" in text


def test_summary_says_n_a_when_nothing_was_evaluated(tmp_path: Path) -> None:
    (tmp_path / "report.json").write_text(json.dumps(_report(None)), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", str(SUMMARY), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "n/a" in result.stdout
    assert "0.00%" not in result.stdout


def test_summary_without_a_report(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-I", str(SUMMARY), str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "did not finish" in result.stdout
