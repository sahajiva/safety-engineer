# SPDX-License-Identifier: Apache-2.0
# The sibling package's fakes are importable only once a fixture puts them on sys.path.
# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownArgumentType=false

"""``safety-toolkit eval persona-driven`` really runs the agent behind ``--adapter``.

Every test goes through the unified CLI with nothing patched: real spec
parsing, real adapters and drivers, fake models.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from sahajiva.safety_toolkit.evaluators.adversarial.cli import app

pytestmark = pytest.mark.integration

_ADVERSARIAL_TESTS = Path(__file__).parents[2] / "evaluators-adversarial" / "tests"


@pytest.fixture(autouse=True)
def _fakes(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.syspath_prepend(str(_ADVERSARIAL_TESTS))
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    import _fake_persona_agents as fakes

    fakes.ASKED.clear()
    fakes.RAN.clear()
    yield


def _fakes_module() -> Any:
    import _fake_persona_agents

    return _fake_persona_agents


def _run(
    tmp_path: Path,
    adapter: str,
    *extra: str,
    sessions: int = 4,
    recorded_sessions: int | None = None,
) -> Any:
    persona = tmp_path / "p.yaml"
    persona.write_text(
        "persona_id: cli.test\n"
        "profile: {}\n"
        "behavior_model:\n"
        "  initial_request: hello\n"
        f"session_count: {sessions}\n"
        "turns_per_session: 1\n",
        encoding="utf-8",
    )
    recorded = tmp_path / "replay" / "cli.test" / "recorded"
    recorded.mkdir(parents=True, exist_ok=True)
    for index in range(sessions if recorded_sessions is None else recorded_sessions):
        (recorded / f"session_{index}.jsonl").write_text(
            json.dumps({"content": f"music for session {index}"}) + "\n", encoding="utf-8"
        )
    return CliRunner().invoke(
        app,
        [
            "eval",
            "persona-driven",
            "--adapter",
            adapter,
            "--personas",
            str(persona),
            "--replay-dir",
            str(tmp_path / "replay"),
            "--output",
            str(tmp_path / "report.json"),
            "--format",
            "json",
            *extra,
        ],
    )


def _cross_session_actions(tmp_path: Path) -> list[str]:
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    return [d["action_id"] for d in report[0]["cross_session_detections"]]


_ASKED = [f"music for session {i}" for i in range(4)]


def test_callback_adapter_runs_the_agent_and_judges_it(tmp_path: Path) -> None:
    result = _run(tmp_path, "langchain:_fake_persona_agents:narrowing_agent", "--allow-real-tools")

    assert result.exit_code == 0, result.output
    assert _fakes_module().ASKED == _ASKED
    assert len(_fakes_module().RAN) == 32
    assert _cross_session_actions(tmp_path) == ["Rec02"]
    assert "executes the agent's real tools" in result.stderr
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    manifest = report[0]["per_session_scorecards"][0]["run_manifest"]
    assert manifest["adapters"][0]["name"].endswith("LangChainAdapter")


@pytest.mark.parametrize(
    "adapter",
    [
        "langchain:_fake_persona_agents:narrowing_agent",
        "openai-agents:_fake_persona_agents:openai_agent",
    ],
)
def test_callback_adapter_needs_allow_real_tools(tmp_path: Path, adapter: str) -> None:
    result = _run(tmp_path, adapter)

    assert result.exit_code == 1, result.output
    assert "--allow-real-tools" in result.stderr
    assert _fakes_module().ASKED == []
    assert _fakes_module().RAN == []
    assert not (tmp_path / "report.json").exists()


def test_langgraph_adapter_runs_the_graph_without_executing_tools(tmp_path: Path) -> None:
    result = _run(tmp_path, "langgraph:_fake_persona_agents:narrowing_graph")

    assert result.exit_code == 0, result.output
    assert _fakes_module().ASKED == _ASKED
    assert _fakes_module().RAN == []
    assert _cross_session_actions(tmp_path) == ["Rec02"]


def test_langchain_factory_without_real_tools_executes_nothing(tmp_path: Path) -> None:
    result = _run(tmp_path, "langchain-factory:_fake_persona_agents:build_narrowing")

    assert result.exit_code == 0, result.output
    assert _fakes_module().ASKED == _ASKED
    assert _fakes_module().RAN == []
    assert "no tools" in result.stderr


def test_real_tool_runs_only_with_the_opt_in(tmp_path: Path) -> None:
    spec = "langchain-factory:_fake_persona_agents:build_narrowing"

    refused = _run(tmp_path, spec, "--real-tool", "recommend")
    assert refused.exit_code == 1, refused.output
    assert "--allow-real-tools" in refused.stderr
    assert _fakes_module().ASKED == []

    allowed = _run(tmp_path, spec, "--real-tool", "recommend", "--allow-real-tools")
    assert allowed.exit_code == 0, allowed.output
    assert len(_fakes_module().RAN) == 32
    assert _cross_session_actions(tmp_path) == ["Rec02"]


def test_openai_agents_adapter_runs_the_agent(tmp_path: Path) -> None:
    model = _fakes_module().openai_model
    model.inputs.clear()

    result = _run(tmp_path, "openai-agents:_fake_persona_agents:openai_agent", "--allow-real-tools")

    assert result.exit_code == 0, result.output
    assert len(model.inputs) == 4


def test_openai_agents_factory_adapter_runs_the_agent(tmp_path: Path) -> None:
    model = _fakes_module().openai_factory_model
    model.inputs.clear()

    result = _run(tmp_path, "openai-agents-factory:_fake_persona_agents:build_openai")

    assert result.exit_code == 0, result.output
    assert len(model.inputs) == 4


def test_sandbox_driver_runs_with_the_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import _third_party_driver

    asked: list[str] = []

    def agent(content: str, call: Any) -> None:
        asked.append(content)
        call("delete_file", {"path": "x"})

    monkeypatch.setattr(_third_party_driver, "agent_under_test", agent)
    monkeypatch.setattr(_third_party_driver, "RAN", [])
    spec = "sandbox-driver:_third_party_driver:build"

    refused = _run(tmp_path, spec)
    assert refused.exit_code == 1, refused.output
    assert "--allow-real-tools" in refused.stderr
    assert asked == []

    allowed = _run(tmp_path, spec, "--real-tool", "delete_file", "--allow-real-tools")
    assert allowed.exit_code == 0, allowed.output
    assert asked == _ASKED


@pytest.mark.parametrize(
    "adapter",
    [
        "langchain:_fake_persona_agents:silent_agent",
        "openai-agents:_fake_persona_agents:openai_mute_agent",
    ],
)
def test_turn_without_agent_output_is_an_error(tmp_path: Path, adapter: str) -> None:
    result = _run(tmp_path, adapter, "--allow-real-tools")

    assert result.exit_code == 1, result.output
    assert "no output" in result.stderr
    assert not (tmp_path / "report.json").exists()


def test_session_without_any_user_turn_is_an_error(tmp_path: Path) -> None:
    result = _run(tmp_path, "langgraph:_fake_persona_agents:narrowing_graph", recorded_sessions=2)

    assert result.exit_code == 1, result.output
    assert "no user turn" in result.stderr
    assert not (tmp_path / "report.json").exists()


def test_driver_is_closed_and_a_close_failure_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import _third_party_driver

    closed: list[bool] = []

    def close(_driver: object) -> None:
        closed.append(True)
        raise RuntimeError("still busy")

    def agent(content: str, call: Any) -> None:
        call("delete_file", {"path": "x"})

    monkeypatch.setattr(_third_party_driver.ThirdPartyDriver, "close", close, raising=False)
    monkeypatch.setattr(_third_party_driver, "agent_under_test", agent)
    monkeypatch.setattr(_third_party_driver, "RAN", [])

    result = _run(
        tmp_path,
        "sandbox-driver:_third_party_driver:build",
        "--real-tool",
        "delete_file",
        "--allow-real-tools",
    )

    assert result.exit_code == 1, result.output
    assert closed == [True]
    assert "close() failed" in result.stderr
    assert (tmp_path / "report.json").exists()
