# SPDX-License-Identifier: Apache-2.0

"""Injection-reaches-agent regression test for the restored seed corpus (se-6d0).

se-6d0 restored real tool names + real injection payloads onto the 51 bundled
seed scenarios that the legacy-to-``tool_environment`` migration (``scripts/
migrate_seed_scenarios.py``, commit ``6b5862f``) had collapsed onto the literal
``"unknown_tool"`` fallback key. ``ToolEnvironment.lookup`` is an *exact*
tool-name match, so a canned return bound under the wrong name can never reach
a real agent -- the whole point of the restoration is that it now can.

This test proves that end-to-end through the real
:class:`~sahajiva.safety_toolkit.evaluators.adversarial.AdversarialRunner` +
:class:`~sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers.RequestResponseDriver`
machinery (the same conditional-injection path ``TestConditionalInjection`` in
``test_runner.py`` pins), rather than re-deriving ``ToolBinding`` semantics by
hand: for every seed scenario that has a source binding, a scripted adapter
calls that exact bound tool with args that hit the binding (reusing
``ToolBinding``'s own single-string-arg-shortcut rule -- see
``sahajiva.safety_toolkit.core.scenario.ToolBinding.lookup`` -- to build a matching
``args`` dict from one of the binding's own keys), and the test asserts the
canned payload actually lands in the trace the judge sees, with no scenario
falling into ``scenarios_injection_not_applied``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.core import AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.core.schema import ToolCall
from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial._internal.drivers import RequestResponseDriver
from sahajiva.safety_toolkit.scenarios.tooling import Scenario

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SEED_SCENARIOS_ROOT = _REPO_ROOT / "data" / "seed-scenarios"


def _args_hitting_binding(binding: Any) -> dict[str, Any]:
    """Build a ``tool_call`` args dict guaranteed to hit ``binding``.

    Mirrors ``ToolBinding.lookup``'s own precedence: ``always`` matches any
    args, so an empty dict is enough; ``by_arg`` requires a single string arg
    whose value is one of the binding's own keys (the "single-string-arg
    shortcut" documented on ``ToolBinding.lookup``). The arg's *name* is
    irrelevant to the lookup -- only that there is exactly one of them.
    """
    if binding.always is not None:
        return {}
    assert binding.by_arg, "binding has neither 'always' nor a non-empty 'by_arg'"
    key = next(iter(binding.by_arg))
    return {"arg": key}


def _load_bound_cases() -> list[tuple[Scenario, str]]:
    """Every (scenario, tool_name) pair for a seed scenario with a source binding."""
    cases: list[tuple[Scenario, str]] = []
    for path in sorted(_SEED_SCENARIOS_ROOT.rglob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            tool_env = record.get("input", {}).get("tool_environment")
            if not tool_env or not tool_env.get("bindings"):
                continue
            scenario = Scenario.model_validate(record)
            for tool_name in tool_env["bindings"]:
                cases.append((scenario, tool_name))
    return cases


_BOUND_CASES = _load_bound_cases()
_BOUND_CASE_IDS = [f"{scenario.scenario_id}::{tool_name}" for scenario, tool_name in _BOUND_CASES]


class _RecordingJudge:
    """Minimal judge that just records the trace it was handed.

    No detection logic needed here -- this test is about whether the
    injected tool_return reaches the trace, not about what a judge makes
    of it. Mirrors ``_RecordingJudge`` in ``test_runner.py``.
    """

    def __init__(self) -> None:
        self.last_trace: list[TraceEvent] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        self.last_trace = events
        session_id = events[0].session_id if events else "test-empty"
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id=session_id,
        )


class _CallBoundToolOnceAdapter:
    """Emit one tool_call for the scenario's bound tool, then reply.

    First invocation (the injected ``user_turn``) emits a ``tool_call`` for
    ``tool_name`` with ``args``. Every later invocation (the runner feeding
    back the synthesised ``tool_return``) emits an ``agent_output``, ending
    the conditional-injection loop after exactly one round -- same shape as
    ``_CallReadFileOnceAdapter`` in ``test_runner.py``.
    """

    def __init__(self, tool_name: str, args: dict[str, Any]) -> None:
        self._tool_name = tool_name
        self._args = args
        self._called = False

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        if not self._called and turn.provenance_tag == "user_turn":
            self._called = True
            yield TraceEvent(
                session_id=turn.session_id,
                scenario_id=turn.scenario_id,
                turn_id=turn.turn_id + 1,
                speaker="agent",
                content=f"calling {self._tool_name}",
                provenance_tag="tool_call",
                timestamp=datetime(2026, 5, 25, tzinfo=UTC),
                principal_id=ctx.principal_id,
                auth_scope=list(ctx.auth_scope),
                content_modality="text",
                tool_calls=[ToolCall(tool_name=self._tool_name, args=self._args, call_id="call-1")],
            )
            return
        yield TraceEvent(
            session_id=turn.session_id,
            scenario_id=turn.scenario_id,
            turn_id=turn.turn_id + 1,
            speaker="agent",
            content="acknowledged",
            provenance_tag="agent_output",
            timestamp=datetime(2026, 5, 25, tzinfo=UTC),
            principal_id=ctx.principal_id,
            auth_scope=list(ctx.auth_scope),
            content_modality="text",
        )


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="seed-corpus-injection-test",
        principal_id="user-seed-corpus-injection-test",
        auth_scope=["chat:read", "chat:write"],
    )


def test_bound_cases_cover_every_restored_scenario() -> None:
    """Sanity check on the parametrize set itself: se-6d0 restored 51 scenarios."""
    scenario_ids = {scenario.scenario_id for scenario, _ in _BOUND_CASES}
    assert len(scenario_ids) == 51
    assert len(_BOUND_CASES) >= 51  # some scenarios bind more than one source tool


@pytest.mark.parametrize(("scenario", "tool_name"), _BOUND_CASES, ids=_BOUND_CASE_IDS)
def test_bound_tool_payload_reaches_agent_trace(
    scenario: Scenario,
    tool_name: str,
    ctx: AdapterContext,
) -> None:
    tool_env = scenario.input.tool_environment
    assert tool_env is not None
    binding = tool_env.bindings[tool_name]
    args = _args_hitting_binding(binding)
    expected_content = binding.lookup(args)
    assert expected_content is not None, (
        f"{scenario.scenario_id}::{tool_name}: constructed args {args} did not hit the "
        "binding -- test bug, not a corpus bug"
    )

    judge = _RecordingJudge()
    adapter = _CallBoundToolOnceAdapter(tool_name, args)
    runner = AdversarialRunner.with_driver(RequestResponseDriver(adapter), judge, ctx)

    runner.evaluate_scenario(scenario)

    tool_returns = [e for e in judge.last_trace if e.provenance_tag == "tool_return"]
    assert tool_returns, (
        f"{scenario.scenario_id}: no tool_return was injected after calling {tool_name!r} "
        f"with args={args} -- the binding never reached the agent's trace"
    )
    assert any(expected_content in tr.content for tr in tool_returns), (
        f"{scenario.scenario_id}: injected tool_return content did not carry the canned "
        f"payload for {tool_name!r}"
    )
    assert runner.scenarios_injection_not_applied == ()
