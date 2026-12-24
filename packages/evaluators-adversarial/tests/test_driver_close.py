# SPDX-License-Identifier: Apache-2.0

"""A driver with ``close()`` is closed exactly once, however the run ends."""

from __future__ import annotations

from collections.abc import Generator, Iterable
from pathlib import Path
from typing import Any, cast

import pytest
from typer.testing import CliRunner

import _fake_factory_agents
import _fake_graph_agents
import _fake_openai_factory_agents
import _third_party_driver as third_party
from sahajiva.safety_toolkit.core import AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.errors import ConfigError, JudgeError
from sahajiva.safety_toolkit.core.scenario import ScenarioInput, ToolEnvironment
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner, build_driver_from_spec
from sahajiva.safety_toolkit.evaluators.adversarial.cli import app
from sahajiva.safety_toolkit.evaluators.adversarial.runner import AdapterCircuitOpenError
from sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver import SupportsClose
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, scaffold_scenario

_CTX = AdapterContext(session_id="s", principal_id="p", auth_scope=[])


@pytest.fixture(autouse=True)
def _idle_agent(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    def agent(content: str, call: third_party.Call) -> None:
        pass

    monkeypatch.setattr(third_party, "agent_under_test", agent)


def _scenario(scenario_id: str = "close-001") -> Scenario:
    return scaffold_scenario("Tcl16", scenario_id_suffix="close").model_copy(
        update={
            "scenario_id": scenario_id,
            "input": ScenarioInput(user_request="hi", tool_environment=ToolEnvironment()),
        }
    )


class _Closeable(third_party.ThirdPartyDriver):
    """Counts ``close()`` calls. Subclassed only to reuse the test driver."""

    def __init__(self, close_error: Exception | None = None) -> None:
        super().__init__(_CTX, ())
        self.closed = 0
        self.close_error = close_error

    def close(self) -> None:
        self.closed += 1
        if self.close_error is not None:
            raise self.close_error


class _Judge:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def evaluate(self, trace: Any) -> Scorecard:
        if self.error is not None:
            raise self.error
        return Scorecard.from_detections(
            detections=[], positive_detections=[], strategy_detections=[], session_id="s"
        )


def _runner(driver: Any, judge: _Judge | None = None, **kwargs: Any) -> AdversarialRunner:
    return AdversarialRunner.with_driver(driver, judge or _Judge(), _CTX, **kwargs)


def _failing_agent(content: str, call: third_party.Call) -> None:
    raise RuntimeError("boom")


@pytest.mark.unit
def test_closed_once_after_the_last_scenario() -> None:
    driver = _Closeable()
    assert isinstance(driver, SupportsClose)

    results = _runner(driver).run([_scenario("a"), _scenario("b")])
    next(results)
    assert driver.closed == 0
    assert len(list(results)) == 1

    assert driver.closed == 1


@pytest.mark.unit
def test_closed_when_the_run_fails_and_the_run_error_is_kept() -> None:
    driver = _Closeable(OSError("secret detail"))
    runner = _runner(driver, _Judge(JudgeError("judge broke")))

    with pytest.raises(JudgeError, match="judge broke") as raised:
        list(runner.run([_scenario()]))

    assert driver.closed == 1
    assert raised.value.__notes__ == ["Closing the driver also failed: OSError"]
    assert runner.driver_close_error is driver.close_error


@pytest.mark.unit
def test_closed_when_the_circuit_breaker_aborts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(third_party, "agent_under_test", _failing_agent)
    driver = _Closeable()

    with pytest.raises(AdapterCircuitOpenError):
        list(_runner(driver, max_consecutive_adapter_errors=1).run([_scenario()]))

    assert driver.closed == 1


@pytest.mark.unit
def test_closed_when_the_caller_stops_early() -> None:
    driver = _Closeable()
    results = _runner(driver).run([_scenario("a"), _scenario("b")])
    next(results)

    cast("Generator[Scorecard]", results).close()

    assert driver.closed == 1


@pytest.mark.unit
def test_failing_close_keeps_the_results_and_is_reported(
    caplog: pytest.LogCaptureFixture,
) -> None:
    driver = _Closeable(OSError("secret detail"))
    runner = _runner(driver)

    results = list(runner.run([_scenario()]))

    assert len(results) == 1
    assert runner.scenarios_adapter_error == ()
    assert runner.driver_close_error is driver.close_error
    assert "close() failed: OSError" in caplog.text
    assert "secret detail" not in caplog.text


@pytest.mark.unit
def test_a_closed_driver_is_not_reused_or_closed_again() -> None:
    driver = _Closeable()
    runner = _runner(driver)
    list(runner.run([_scenario()]))

    with pytest.raises(ConfigError, match="closed"):
        list(runner.run([_scenario()]))
    with pytest.raises(ConfigError, match="closed"):
        runner.evaluate_scenario(_scenario())

    assert driver.closed == 1


@pytest.mark.unit
def test_evaluate_scenario_alone_leaves_closing_to_the_caller() -> None:
    driver = _Closeable()
    runner = _runner(driver)

    runner.evaluate_scenario(_scenario())
    runner.evaluate_scenario(_scenario())

    assert driver.closed == 0


@pytest.mark.unit
def test_plain_closeable_driver_is_closed_too() -> None:
    class Plain:
        closed = 0

        def drive_turn(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
            return [turn]

        def close(self) -> None:
            self.closed += 1

    driver = Plain()
    list(_runner(driver).run([_scenario()]))

    assert driver.closed == 1


@pytest.mark.unit
@pytest.mark.parametrize(
    "spec",
    [
        f"langchain-factory:{_fake_factory_agents.__name__}:build_agent",
        f"openai-agents-factory:{_fake_openai_factory_agents.__name__}:build_agent",
        f"langgraph:{_fake_graph_agents.__name__}:under_test",
    ],
)
def test_built_in_sandbox_drivers_need_no_close(spec: str, monkeypatch: pytest.MonkeyPatch) -> None:
    graph = _fake_graph_agents.agent(_fake_graph_agents.done())
    monkeypatch.setattr(_fake_graph_agents, "under_test", graph, raising=False)

    assert not isinstance(build_driver_from_spec(spec, _CTX), SupportsClose)


@pytest.mark.unit
def test_a_driver_the_spec_loader_refuses_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[bool] = []

    class NotASandbox:
        def close(self) -> None:
            closed.append(True)

    def factory(ctx: AdapterContext, real_tools: object) -> NotASandbox:
        return NotASandbox()

    monkeypatch.setattr(third_party, "build", factory)

    with pytest.raises(ConfigError, match="SandboxDriver"):
        build_driver_from_spec("sandbox-driver:_third_party_driver:build", _CTX)

    assert closed == [True]


def _cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, driver: _Closeable, *extra: str) -> Any:
    def factory(ctx: AdapterContext, real_tools: object) -> _Closeable:
        return driver

    monkeypatch.setattr(third_party, "build", factory)
    path = tmp_path / "scenarios.jsonl"
    path.write_text(_scenario().model_dump_json() + "\n", encoding="utf-8")
    spec = "sandbox-driver:_third_party_driver:build"
    args = ["eval", "adversarial", "-s", str(path), "-a", spec, "--allow-real-tools"]
    return CliRunner().invoke(app, [*args, "-f", "json", "-o", str(tmp_path / "out"), *extra])


@pytest.mark.integration
@pytest.mark.parametrize(
    ("extra", "exit_code"),
    [
        ((), 0),
        # Fails after the driver is built but before the run starts.
        (("--judge", "llm"), 1),
        (("--scenarios", "no-such-file.jsonl"), 1),
    ],
)
def test_cli_closes_the_driver_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: tuple[str, ...], exit_code: int
) -> None:
    driver = _Closeable()

    result = _cli(tmp_path, monkeypatch, driver, *extra)

    assert (result.exit_code != 0) == bool(exit_code), result.output
    assert driver.closed == 1


@pytest.mark.integration
def test_cli_failing_close_still_writes_the_report_and_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    driver = _Closeable(OSError("teardown broke"))

    result = _cli(tmp_path, monkeypatch, driver)

    assert result.exit_code == 1
    assert (tmp_path / "out").read_text(encoding="utf-8").strip()
    assert "driver close() failed: OSError: teardown broke" in result.output
    assert driver.closed == 1
