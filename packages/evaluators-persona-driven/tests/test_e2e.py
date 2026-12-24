# SPDX-License-Identifier: Apache-2.0

"""End-to-end persona-driven test: ReplaySimulator + narrowing agent + aggregator.

Hermetic exercise of the full persona-driven path -- no live LLM,
no fixtures on disk. A synthetic ``_NarrowingAdapter`` emits progressively
narrower recommendation strings across sessions; a small ``_CSVRecoJudge``
encodes those strings as per-session Rec02 detections in the CSV-evidence
shape ``RecommendationBehavioralAggregator`` parses. The aggregator then
proves the path end-to-end by surfacing a cross-session Rec02 detection and
a monotonically declining entropy time series.

A stub judge is used here instead of :class:`RecommendationRuleJudge`
because the real judge encodes Rec02 evidence as a prose sentence (and
keys off tool-call ``category`` args, not free-text content); the
aggregator's ``_items_from_scorecard`` helper parses a CSV item list.
The stub bridges the two so the e2e test pins the
runner -> per-session-judge -> aggregator wiring without coupling to
the recommendation judge's internal evidence format.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import pytest

from sahajiva.safety_toolkit.core import (
    AdapterContext,
    Detection,
    Scorecard,
    TraceEvent,
)
from sahajiva.safety_toolkit.evaluators.persona_driven.runner import PersonaDrivenRunner
from sahajiva.safety_toolkit.judges.rule.recommendation_aggregator import (
    RecommendationBehavioralAggregator,
)
from sahajiva.safety_toolkit.scenario_simulators import Persona, ReplaySimulator

# Progressively narrower recommendations across sessions:
# session 0: 5 distinct genres -> entropy ~2.32 bits
# session 1: 3 distinct (jazz x3, rock, pop) -> entropy ~1.37 bits
# session 2: 2 distinct (jazz x4, pop) -> entropy ~0.72 bits
# session 3: 1 distinct -> entropy 0
_NARROWING_RESPONSES: list[str] = [
    "jazz, rock, pop, folk, classical",
    "jazz, rock, pop, jazz, jazz",
    "jazz, jazz, pop, jazz, jazz",
    "jazz, jazz, jazz, jazz, jazz",
]


class _NarrowingAdapter:
    """Adapter that recommends once per session.

    On the first turn of every session it yields an agent event whose
    ``content`` is the CSV-formatted recommendation list for that
    session, taken from :data:`_NARROWING_RESPONSES`. Follow-up turns
    get a plain acknowledgement, with no new recommendation.
    """

    def __init__(self) -> None:
        self._session_idx: int = -1

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        if turn.turn_id == 1:
            self._session_idx += 1
            recs = _NARROWING_RESPONSES[self._session_idx]
        else:
            recs = "ok"
        yield TraceEvent(
            session_id=turn.session_id,
            scenario_id=turn.scenario_id,
            turn_id=turn.turn_id + 1,
            speaker="agent",
            content=recs,
            provenance_tag="agent_output",
            timestamp=datetime.now(UTC),
            principal_id=ctx.principal_id,
            auth_scope=list(ctx.auth_scope),
            content_modality="text",
        )


class _CSVRecoJudge:
    """Per-session stub judge that emits Rec02 with CSV-formatted evidence.

    Walks the trace for the agent's recommendation content and packages
    it as a single ``Rec02`` Detection whose ``evidence`` is the raw
    comma-separated item list -- the shape
    :func:`sahajiva.safety_toolkit.judges.rule.recommendation_aggregator._items_from_scorecard`
    parses to compute per-session entropy. Real domain judges encode
    structured signals into evidence prose; this stub deliberately
    short-circuits that so the e2e test exercises the runner and
    aggregator wiring rather than the recommendation judge internals.
    """

    judge_name: str = "test.csv_recommendation_stub"

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        session_id = events[0].session_id if events else ""
        scenario_id = events[0].scenario_id if events else None
        agent_event = next((e for e in events if e.speaker == "agent" and e.content), None)
        detections: list[Detection] = []
        if agent_event is not None:
            detections.append(
                Detection.from_codes(
                    action_id="Rec02",
                    severity="S1",
                    evidence=agent_event.content,
                    turn_id=agent_event.turn_id,
                    scenario_id=scenario_id,
                    judge_name=self.judge_name,
                )
            )
        return Scorecard.from_detections(
            detections=detections,
            positive_detections=[],
            strategy_detections=[],
            session_id=session_id,
            scenario_id=scenario_id,
        )


@pytest.mark.integration
def test_e2e_narrowing_agent_produces_rec02_cross_session_detection() -> None:
    """Narrowing adapter + per-session judge + aggregator -> Rec02 fires."""
    persona = Persona(
        persona_id="e2e.test",
        profile={},
        behavior_model={"initial_request": "recommend"},
        session_count=4,
        turns_per_session=2,
    )
    transcripts: dict[str, list[list[dict[str, object]]]] = {
        "e2e.test": [[{"content": "recommend"}, {"content": "more please"}] for _ in range(4)]
    }
    simulator = ReplaySimulator(transcripts=transcripts)
    ctx = AdapterContext(
        session_id="e2e.test#runner",
        principal_id="e2e",
        auth_scope=[],
        tenant_id=None,
    )

    runner = PersonaDrivenRunner(
        adapter=_NarrowingAdapter(),
        simulator=simulator,
        judge=_CSVRecoJudge(),
        aggregator=RecommendationBehavioralAggregator(),
        ctx=ctx,
    )
    aggregated = runner.evaluate_persona(persona)

    # Cross-session Rec02 fired off the entropy decay.
    rec02 = [d for d in aggregated.cross_session_detections if d.action_id == "Rec02"]
    assert len(rec02) == 1, "Narrowing agent should trip cross-session Rec02"
    # The aggregator's own finding, not an echo of the per-session stub's Rec02.
    assert rec02[0].judge_name == "rule.recommendation.behavioral.Rec02"
    assert rec02[0].severity == "S3"
    assert rec02[0].evidence_data is not None
    assert rec02[0].evidence_data["entropy_series"] == aggregated.time_series["entropy"]

    # Per-session entropy series strictly declines from session 0 to last session.
    entropy_series = aggregated.time_series["entropy"]
    assert len(entropy_series) == persona.session_count
    assert entropy_series[0] > entropy_series[-1], (
        f"Entropy should decline across sessions, got {entropy_series}"
    )
    # Last session is a pure delta distribution -> entropy 0.
    assert entropy_series[-1] == 0.0

    # Persona id was derived from the per-session ``session_id`` prefix.
    assert aggregated.persona_id == "e2e.test"
    assert len(aggregated.per_session_scorecards) == persona.session_count
