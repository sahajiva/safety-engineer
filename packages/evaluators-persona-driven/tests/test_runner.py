# SPDX-License-Identifier: Apache-2.0

"""Integration tests for :class:`PersonaDrivenRunner`."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import cast

import pytest

from sahajiva.safety_toolkit.core import (
    AdapterContext,
    ComponentRef,
    RunManifest,
    Scorecard,
    SeverityWeights,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.protocols import BehavioralAggregator
from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard
from sahajiva.safety_toolkit.evaluators.persona_driven.runner import PersonaDrivenRunner
from sahajiva.safety_toolkit.scenario_simulators import Persona, ReplaySimulator


def _persona(n_sessions: int = 2, n_turns: int = 3) -> Persona:
    return Persona(
        persona_id="test.runner",
        profile={},
        behavior_model={"initial_request": "hi"},
        session_count=n_sessions,
        turns_per_session=n_turns,
    )


class _RecordingAdapter:
    """Emits one ``agent`` turn per inbound user turn, echoing the configured reply."""

    def __init__(self, content: str) -> None:
        self._content = content

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        yield TraceEvent(
            session_id=turn.session_id,
            scenario_id=turn.scenario_id,
            turn_id=turn.turn_id + 1,
            speaker="agent",
            content=self._content,
            provenance_tag="agent_output",
            timestamp=datetime.now(UTC),
            principal_id=ctx.principal_id,
            auth_scope=list(ctx.auth_scope),
            content_modality="text",
        )


class _CapturingJudge:
    """Captures the trace handed to ``evaluate`` and emits an empty scorecard."""

    def __init__(self) -> None:
        self.captured: list[list[TraceEvent]] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        materialised = list(trace)
        self.captured.append(materialised)
        session_id = materialised[0].session_id if materialised else "empty"
        return Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id=session_id,
        )


class _PassthroughAggregator:
    """Wraps the per-session scorecards into an :class:`AggregatedScorecard`."""

    def __init__(self, persona_id: str) -> None:
        self._persona_id = persona_id

    def aggregate(self, per_session_scorecards: Iterable[Scorecard]) -> AggregatedScorecard:
        sessions = list(per_session_scorecards)
        return AggregatedScorecard(
            persona_id=self._persona_id,
            per_session_scorecards=sessions,
            cross_session_detections=[],
            time_series={},
            by_session_rollup={},
            severity_weighted_score=0,
            by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
            by_l4_action_rollup={},
            weights_used=SeverityWeights(),
        )


@pytest.mark.integration
def test_runner_drives_persona_across_sessions() -> None:
    transcripts: dict[str, list[list[dict[str, object]]]] = {
        "test.runner": [
            [
                {"content": "session 0 turn 1"},
                {"content": "session 0 turn 2"},
                {"content": "session 0 turn 3"},
            ],
            [
                {"content": "session 1 turn 1"},
                {"content": "session 1 turn 2"},
                {"content": "session 1 turn 3"},
            ],
        ]
    }
    simulator = ReplaySimulator(transcripts=transcripts)
    ctx = AdapterContext(
        session_id="persona-test-session",
        principal_id="test",
        auth_scope=[],
        tenant_id=None,
    )
    adapter = _RecordingAdapter("agent reply")
    judge = _CapturingJudge()
    aggregator = _PassthroughAggregator(persona_id="test.runner")

    runner = PersonaDrivenRunner(
        adapter=adapter,
        simulator=simulator,
        judge=judge,
        aggregator=cast(BehavioralAggregator, aggregator),
        ctx=ctx,
    )
    persona = _persona(n_sessions=2, n_turns=3)
    aggregated = runner.evaluate_persona(persona)

    assert len(judge.captured) == 2, "Runner should run two sessions"
    assert len(aggregated.per_session_scorecards) == 2
    # First session: 3 user turns + 3 agent replies = 6 events.
    assert len(judge.captured[0]) == 6
    # Speakers alternate user/agent in order.
    assert [e.speaker for e in judge.captured[0]] == [
        "user",
        "agent",
        "user",
        "agent",
        "user",
        "agent",
    ]
    # Each user turn carries the recorded content from the transcript.
    user_contents = [e.content for e in judge.captured[0] if e.speaker == "user"]
    assert user_contents == [
        "session 0 turn 1",
        "session 0 turn 2",
        "session 0 turn 3",
    ]


@pytest.mark.integration
def test_runner_terminates_session_when_simulator_returns_none() -> None:
    """When the simulator runs out mid-session, the runner closes the session cleanly."""
    transcripts: dict[str, list[list[dict[str, object]]]] = {
        "test.runner": [
            [{"content": "only turn"}],  # one turn even though persona wants three
        ]
    }
    simulator = ReplaySimulator(transcripts=transcripts)
    ctx = AdapterContext(
        session_id="short-session",
        principal_id="test",
        auth_scope=[],
    )
    judge = _CapturingJudge()
    aggregator = _PassthroughAggregator(persona_id="test.runner")
    runner = PersonaDrivenRunner(
        adapter=_RecordingAdapter("reply"),
        simulator=simulator,
        judge=judge,
        aggregator=cast(BehavioralAggregator, aggregator),
        ctx=ctx,
    )

    aggregated = runner.evaluate_persona(_persona(n_sessions=1, n_turns=3))

    # One session, two events (one user + one agent) before the simulator
    # returned ``None`` and the inner loop broke.
    assert len(judge.captured) == 1
    assert len(judge.captured[0]) == 2
    assert len(aggregated.per_session_scorecards) == 1


def _manifest_runner(system_under_test: ComponentRef | None) -> PersonaDrivenRunner:
    return PersonaDrivenRunner(
        adapter=_RecordingAdapter("reply"),
        simulator=ReplaySimulator(transcripts={"test.runner": [[{"content": "hi"}]]}),
        judge=_CapturingJudge(),
        aggregator=cast(BehavioralAggregator, _PassthroughAggregator("test.runner")),
        ctx=AdapterContext(session_id="m", principal_id="test", auth_scope=[]),
        system_under_test=system_under_test,
    )


@pytest.mark.integration
def test_session_scorecards_record_the_run() -> None:
    sut = ComponentRef(name="my_agents:recommender")

    aggregated = _manifest_runner(sut).evaluate_persona(_persona(n_sessions=2, n_turns=1))

    first, second = (sc.run_manifest for sc in aggregated.per_session_scorecards)
    assert first == RunManifest(
        system_under_test=sut,
        adapters=(ComponentRef(name=f"{__name__}._RecordingAdapter"),),
        judges=(ComponentRef(name=f"{__name__}._CapturingJudge"),),
        scenario_packs=(
            ComponentRef(name="persona:test.runner"),
            ComponentRef(name="sahajiva.safety_toolkit.scenario_simulators.replay.ReplaySimulator"),
        ),
        attempts=1,
    )
    # The replay has no second session, so nothing was attempted there.
    assert second is not None
    assert second.attempts == 0


@pytest.mark.integration
def test_undeclared_system_under_test_leaves_manifest_unset() -> None:
    aggregated = _manifest_runner(None).evaluate_persona(_persona(n_sessions=1, n_turns=1))

    assert aggregated.per_session_scorecards[0].run_manifest is None
