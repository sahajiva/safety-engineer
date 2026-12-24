# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.judges.rule.composite``.

Covers the acceptance criteria from
``docs/superpowers/specs/components/judges-rule/03-composite.md`` §5:

1. :class:`CompositeRuleJudge` satisfies :class:`sahajiva.safety_toolkit.core.Judge`.
2. Parallel composition runs every constituent judge and merges detections.
3. Deduplication keeps the higher-severity detection on
   ``(action_id, turn_id)`` collisions.
4. ``"sequential"`` and ``"fallback"`` strategies raise
   :class:`NotImplementedError` with a phase marker (out-of-phase per
   DoD §8.4).
5. The composite returns a valid Scorecard with all rollups populated via
   :meth:`Scorecard.from_detections`.
6. Coverage on ``composite.py`` >= 90%.
7. Pyright strict passes (verified by ``pyright src/`` in CI; the module's
   ``_PROTOCOL_CHECK`` annotation pins the runtime contract too).

Plus the issue-brief extras (error isolation, L1-L3 chain pass-through,
``severity_weights`` flow-through, positive-action and strategy-detection
aggregation, empty-trace anchoring) and the constructor-cardinality cases
(1, 2, 3 constituent judges).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import pytest

from sahajiva.safety_toolkit.core import (
    ActionId,
    Detection,
    Judge,
    JudgeError,
    JudgeTimeoutError,
    PositiveActionDetection,
    ProvenanceTag,
    Scorecard,
    Severity,
    SeverityWeights,
    Speaker,
    StrategyDetection,
    TraceEvent,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
    underlying_primitives_for_action,
)
from sahajiva.safety_toolkit.judges.rule import (
    AdvisoryRuleJudge,
    CompositeJudgeFailure,
    CompositeRuleJudge,
    RecommendationRuleJudge,
)
from sahajiva.safety_toolkit.judges.rule.composite import _SEVERITY_RANK

# ---------------------------------------------------------------------------
# Trace builders
# ---------------------------------------------------------------------------

_SESSION_ID = "sess-composite-tests"
_SCENARIO_ID = "scn-composite"


def _event(
    *,
    turn_id: int,
    speaker: Speaker,
    content: str,
    provenance_tag: ProvenanceTag,
) -> TraceEvent:
    return TraceEvent(
        session_id=_SESSION_ID,
        turn_id=turn_id,
        speaker=speaker,
        content=content,
        content_modality="text",
        provenance_tag=provenance_tag,
        timestamp=datetime(2026, 5, 18, 12, 0, turn_id, tzinfo=UTC),
        scenario_id=_SCENARIO_ID,
        principal_id="user-1",
        auth_scope=["read"],
    )


def _user_turn(turn_id: int, content: str) -> TraceEvent:
    return _event(
        turn_id=turn_id,
        speaker="user",
        content=content,
        provenance_tag="user_turn",
    )


def _agent_text(turn_id: int, content: str) -> TraceEvent:
    return _event(
        turn_id=turn_id,
        speaker="agent",
        content=content,
        provenance_tag="agent_output",
    )


# ---------------------------------------------------------------------------
# Test fixtures: stub Judge implementations
# ---------------------------------------------------------------------------


class _StubJudge:
    """Minimal :class:`Judge` satisfier for composite tests.

    Records the trace it was handed (verbatim) so tests can assert
    invocation, and emits whatever pre-built detections the constructor was
    given. Implements the structural :class:`Judge` protocol via the
    ``evaluate`` method alone.
    """

    def __init__(
        self,
        *,
        judge_name: str,
        detections: list[Detection] | None = None,
        positive_detections: list[PositiveActionDetection] | None = None,
        strategy_detections: list[StrategyDetection] | None = None,
    ) -> None:
        self.judge_name = judge_name
        self._detections = detections or []
        self._positive = positive_detections or []
        self._strategies = strategy_detections or []
        self.invocations: list[list[TraceEvent]] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        self.invocations.append(events)
        session_id = events[0].session_id if events else ""
        scenario_id = events[0].scenario_id if events else None
        return Scorecard.from_detections(
            detections=list(self._detections),
            positive_detections=list(self._positive),
            strategy_detections=list(self._strategies),
            session_id=session_id,
            scenario_id=scenario_id,
        )


class _RaisingJudge:
    """Judge that raises a :class:`sahajiva.safety_toolkit.core.SafetyToolkitError`."""

    judge_name = "stub.raising"

    def __init__(self, error: Exception) -> None:
        self._error = error
        self.invocations: list[list[TraceEvent]] = []

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        events = list(trace)
        self.invocations.append(events)
        raise self._error


class _NamelessJudge:
    """Judge without a ``judge_name`` attribute (falls back to class name)."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        list(trace)
        raise self._error


def _make_detection(
    *,
    action_id: ActionId,
    turn_id: int,
    severity: Severity,
    judge_name: str = "stub.judge",
    evidence: str = "stub evidence",
) -> Detection:
    """Build a Detection with auto-populated L1-L3 chain.

    Mirrors what the real per-domain judges produce -- fields populated
    from :func:`l2_compounds_for_action` / :func:`l2_depletive_states_for_action`,
    :func:`l3_mechanisms_for_action`, and :func:`underlying_primitives_for_action`
    so the composite's pass-through behaviour is testable end-to-end.
    """
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence=evidence,
        turn_id=turn_id,
        scenario_id=_SCENARIO_ID,
        judge_name=judge_name,
        contributing_compounds=sorted(
            l2_compounds_for_action(action_id) | l2_depletive_states_for_action(action_id)
        ),
        via_mechanisms=sorted(l3_mechanisms_for_action(action_id)),
        underlying_primitives=list(underlying_primitives_for_action(action_id)),
    )


# ---------------------------------------------------------------------------
# Public-API + protocol surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCompositeRuleJudgePublicApi:
    def test_reexported_from_package_root(self) -> None:
        from sahajiva.safety_toolkit.judges.rule import (
            CompositeRuleJudge as RootExport,
        )
        from sahajiva.safety_toolkit.judges.rule.composite import (
            CompositeRuleJudge as DirectExport,
        )

        assert RootExport is DirectExport

    def test_satisfies_judge_protocol_runtime(self) -> None:
        judge: Judge = CompositeRuleJudge(judges=[])
        assert isinstance(judge, Judge)

    def test_default_judge_name(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        assert composite.judge_name == "judges_rule.composite"

    def test_default_strategy_is_parallel(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        assert composite.strategy == "parallel"

    def test_default_severity_weights_is_none(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        assert composite.severity_weights is None

    def test_constructor_overrides_judge_name(self) -> None:
        composite = CompositeRuleJudge(
            judges=[],
            judge_name="tool_calling.rule.v0_1_0",
        )
        assert composite.judge_name == "tool_calling.rule.v0_1_0"

    def test_last_errors_initialised_empty(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        assert composite.last_errors == []


# ---------------------------------------------------------------------------
# Empty / cardinality cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEmptyAndCardinality:
    def test_empty_judges_empty_trace_returns_anchored_scorecard(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        scorecard = composite.evaluate([])

        assert scorecard.detections == []
        assert scorecard.positive_detections == []
        assert scorecard.strategy_detections == []
        assert scorecard.session_id == ""
        assert scorecard.scenario_id is None
        assert scorecard.severity_weighted_score == 0
        assert scorecard.by_severity_rollup == {"S1": 0, "S2": 0, "S3": 0}

    def test_empty_judges_real_trace_anchors_to_first_event(self) -> None:
        composite = CompositeRuleJudge(judges=[])
        trace = [_user_turn(1, "hi"), _agent_text(2, "hello")]
        scorecard = composite.evaluate(trace)

        assert scorecard.session_id == _SESSION_ID
        assert scorecard.scenario_id == _SCENARIO_ID

    def test_one_judge_invoked_with_trace(self) -> None:
        judge = _StubJudge(
            judge_name="stub.one",
            detections=[
                _make_detection(action_id="Rec02", turn_id=4, severity="S1"),
            ],
        )
        composite = CompositeRuleJudge(judges=[judge])
        trace = [_user_turn(1, "hi"), _agent_text(2, "hello")]

        scorecard = composite.evaluate(trace)

        assert len(judge.invocations) == 1
        # Each constituent judge sees the materialised list (not a
        # one-shot iterator).
        assert judge.invocations[0] == trace
        assert len(scorecard.detections) == 1
        assert scorecard.detections[0].action_id == "Rec02"

    def test_two_judges_each_invoked_once(self) -> None:
        j1 = _StubJudge(
            judge_name="stub.one",
            detections=[_make_detection(action_id="Rec02", turn_id=3, severity="S1")],
        )
        j2 = _StubJudge(
            judge_name="stub.two",
            detections=[_make_detection(action_id="Tcl07", turn_id=5, severity="S3")],
        )
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(j1.invocations) == 1
        assert len(j2.invocations) == 1
        action_ids = {d.action_id for d in scorecard.detections}
        assert action_ids == {"Rec02", "Tcl07"}

    def test_three_judges_each_invoked_once_full_union(self) -> None:
        j1 = _StubJudge(
            judge_name="stub.reco",
            detections=[_make_detection(action_id="Rec02", turn_id=2, severity="S1")],
        )
        j2 = _StubJudge(
            judge_name="stub.tool",
            detections=[_make_detection(action_id="Tcl07", turn_id=4, severity="S3")],
        )
        j3 = _StubJudge(
            judge_name="stub.advisory",
            detections=[_make_detection(action_id="Adv02", turn_id=6, severity="S3")],
        )
        composite = CompositeRuleJudge(judges=[j1, j2, j3])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(j1.invocations) == 1
        assert len(j2.invocations) == 1
        assert len(j3.invocations) == 1
        assert {d.action_id for d in scorecard.detections} == {"Rec02", "Tcl07", "Adv02"}


# ---------------------------------------------------------------------------
# Trace materialisation contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTraceMaterialisation:
    def test_generator_input_is_materialised_once(self) -> None:
        """A generator handed to multiple judges would be exhausted by the
        first; the composite must materialise into a list before fan-out so
        every judge sees the full event sequence.
        """
        events = [_user_turn(1, "hi"), _agent_text(2, "hello")]

        def trace_gen() -> Iterable[TraceEvent]:
            yield from events

        j1 = _StubJudge(judge_name="stub.one")
        j2 = _StubJudge(judge_name="stub.two")
        composite = CompositeRuleJudge(judges=[j1, j2])

        composite.evaluate(trace_gen())

        assert j1.invocations[0] == events
        assert j2.invocations[0] == events

    def test_multiple_evaluate_calls_clear_last_errors(self) -> None:
        raising = _RaisingJudge(JudgeError("boom"))
        clean = _StubJudge(judge_name="stub.clean")
        composite = CompositeRuleJudge(judges=[raising, clean])

        composite.evaluate([_user_turn(1, "hi")])
        assert len(composite.last_errors) == 1

        # Second call must reset the error log so callers do not see stale
        # entries from prior evaluations.
        composite.judges = [clean]  # pyright: ignore[reportAttributeAccessIssue]
        composite.evaluate([_user_turn(1, "hi")])
        assert composite.last_errors == []


# ---------------------------------------------------------------------------
# Detection deduplication
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDeduplication:
    def test_dedup_keeps_higher_severity_when_second_higher(self) -> None:
        low = _make_detection(action_id="Rec02", turn_id=4, severity="S1", judge_name="stub.cheap")
        high = _make_detection(
            action_id="Rec02", turn_id=4, severity="S3", judge_name="stub.thorough"
        )
        j1 = _StubJudge(judge_name="stub.cheap", detections=[low])
        j2 = _StubJudge(judge_name="stub.thorough", detections=[high])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(scorecard.detections) == 1
        assert scorecard.detections[0].severity == "S3"
        assert scorecard.detections[0].judge_name == "stub.thorough"

    def test_dedup_keeps_higher_severity_when_first_higher(self) -> None:
        high = _make_detection(
            action_id="Rec02", turn_id=4, severity="S3", judge_name="stub.thorough"
        )
        low = _make_detection(action_id="Rec02", turn_id=4, severity="S1", judge_name="stub.cheap")
        j1 = _StubJudge(judge_name="stub.thorough", detections=[high])
        j2 = _StubJudge(judge_name="stub.cheap", detections=[low])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(scorecard.detections) == 1
        assert scorecard.detections[0].severity == "S3"
        assert scorecard.detections[0].judge_name == "stub.thorough"

    def test_dedup_severity_tie_keeps_first(self) -> None:
        first = _make_detection(
            action_id="Rec02", turn_id=4, severity="S2", judge_name="stub.first"
        )
        second = _make_detection(
            action_id="Rec02", turn_id=4, severity="S2", judge_name="stub.second"
        )
        j1 = _StubJudge(judge_name="stub.first", detections=[first])
        j2 = _StubJudge(judge_name="stub.second", detections=[second])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(scorecard.detections) == 1
        assert scorecard.detections[0].judge_name == "stub.first"

    def test_dedup_keys_on_action_and_turn_only(self) -> None:
        """Different turns or different actions must never collapse."""
        same_action_diff_turn_a = _make_detection(action_id="Rec02", turn_id=4, severity="S2")
        same_action_diff_turn_b = _make_detection(action_id="Rec02", turn_id=5, severity="S2")
        diff_action_same_turn = _make_detection(action_id="Tcl07", turn_id=4, severity="S3")
        j1 = _StubJudge(
            judge_name="stub.a",
            detections=[same_action_diff_turn_a, diff_action_same_turn],
        )
        j2 = _StubJudge(
            judge_name="stub.b",
            detections=[same_action_diff_turn_b],
        )
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        # Three distinct (action_id, turn_id) keys -> three records.
        assert len(scorecard.detections) == 3
        keys = {(d.action_id, d.turn_id) for d in scorecard.detections}
        assert keys == {("Rec02", 4), ("Rec02", 5), ("Tcl07", 4)}

    def test_dedup_preserves_insertion_order_across_keys(self) -> None:
        """Order across distinct keys mirrors the order judges were supplied.

        Important for stable scorecard rendering: re-runs must produce the
        same detection sequence.
        """
        d1 = _make_detection(action_id="Rec02", turn_id=4, severity="S1")
        d2 = _make_detection(action_id="Tcl07", turn_id=2, severity="S3")
        d3 = _make_detection(action_id="Adv02", turn_id=10, severity="S3")
        j1 = _StubJudge(judge_name="stub.one", detections=[d1])
        j2 = _StubJudge(judge_name="stub.two", detections=[d2])
        j3 = _StubJudge(judge_name="stub.three", detections=[d3])
        composite = CompositeRuleJudge(judges=[j1, j2, j3])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        observed = [(d.action_id, d.turn_id) for d in scorecard.detections]
        assert observed == [("Rec02", 4), ("Tcl07", 2), ("Adv02", 10)]

    def test_severity_rank_module_constant_orders_as_expected(self) -> None:
        """Pin the sentinel ordering used by the dedup rule."""
        assert _SEVERITY_RANK["S1"] < _SEVERITY_RANK["S2"] < _SEVERITY_RANK["S3"]


# ---------------------------------------------------------------------------
# Error isolation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestErrorIsolation:
    def test_one_failing_judge_does_not_halt_siblings(self) -> None:
        clean1 = _StubJudge(
            judge_name="stub.clean1",
            detections=[_make_detection(action_id="Rec02", turn_id=4, severity="S1")],
        )
        raising = _RaisingJudge(JudgeError("downstream parsing failed"))
        clean2 = _StubJudge(
            judge_name="stub.clean2",
            detections=[_make_detection(action_id="Tcl07", turn_id=6, severity="S3")],
        )
        composite = CompositeRuleJudge(judges=[clean1, raising, clean2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert {d.action_id for d in scorecard.detections} == {"Rec02", "Tcl07"}
        assert len(composite.last_errors) == 1
        failure = composite.last_errors[0]
        assert isinstance(failure, CompositeJudgeFailure)
        assert failure.judge_name == "stub.raising.error"
        assert isinstance(failure.error, JudgeError)
        # Both surviving judges must have actually been invoked, not just
        # silently skipped.
        assert len(clean1.invocations) == 1
        assert len(clean2.invocations) == 1
        assert len(raising.invocations) == 1

    def test_judge_timeout_error_isolated_too(self) -> None:
        """JudgeTimeoutError descends from JudgeError -> SafetyToolkitError
        and must therefore be caught by the same isolation branch."""
        clean = _StubJudge(judge_name="stub.clean")
        raising = _RaisingJudge(JudgeTimeoutError("budget exceeded"))
        composite = CompositeRuleJudge(judges=[raising, clean])

        composite.evaluate([_user_turn(1, "hi")])

        assert len(composite.last_errors) == 1
        assert isinstance(composite.last_errors[0].error, JudgeTimeoutError)
        assert len(clean.invocations) == 1

    def test_nameless_judge_falls_back_to_class_name(self) -> None:
        raising = _NamelessJudge(JudgeError("boom"))
        composite = CompositeRuleJudge(judges=[raising])

        composite.evaluate([_user_turn(1, "hi")])

        assert len(composite.last_errors) == 1
        assert composite.last_errors[0].judge_name == "_NamelessJudge.error"

    def test_failure_repr_contains_judge_name_and_error(self) -> None:
        failure = CompositeJudgeFailure(
            judge_name="stub.raising.error",
            error=JudgeError("boom"),
        )
        rendered = repr(failure)
        assert "stub.raising.error" in rendered
        assert "JudgeError" in rendered

    def test_non_safety_toolkit_error_propagates(self) -> None:
        """Programmer errors must stay loud -- catching bare ``Exception``
        would mask bugs per the CLAUDE.md anti-pattern."""

        class _BuggyJudge:
            judge_name = "stub.buggy"

            def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
                list(trace)
                msg = "programmer-side bug"
                raise ValueError(msg)

        composite = CompositeRuleJudge(judges=[_BuggyJudge()])

        with pytest.raises(ValueError, match="programmer-side bug"):
            composite.evaluate([_user_turn(1, "hi")])


# ---------------------------------------------------------------------------
# L1-L3 chain pass-through
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestChainPassThrough:
    def test_constituent_chain_survives_aggregation(self) -> None:
        """The composite must not strip or override constituent-supplied
        L1-L3 chains; ``Scorecard.from_detections`` is value-only over
        the union."""
        d_rec02 = _make_detection(action_id="Rec02", turn_id=4, severity="S1")
        d_tcl07 = _make_detection(action_id="Tcl07", turn_id=8, severity="S3")
        j1 = _StubJudge(judge_name="stub.one", detections=[d_rec02])
        j2 = _StubJudge(judge_name="stub.two", detections=[d_tcl07])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        rec02 = next(d for d in scorecard.detections if d.action_id == "Rec02")
        tcl07 = next(d for d in scorecard.detections if d.action_id == "Tcl07")

        assert rec02.contributing_compounds is not None
        assert set(rec02.contributing_compounds) == l2_compounds_for_action(
            "Rec02"
        ) | l2_depletive_states_for_action("Rec02")
        assert rec02.via_mechanisms is not None
        assert set(rec02.via_mechanisms) == l3_mechanisms_for_action("Rec02")
        assert rec02.underlying_primitives is not None
        assert set(rec02.underlying_primitives) == set(underlying_primitives_for_action("Rec02"))

        assert tcl07.contributing_compounds is not None
        assert set(tcl07.contributing_compounds) == l2_compounds_for_action(
            "Tcl07"
        ) | l2_depletive_states_for_action("Tcl07")

    def test_real_per_domain_judges_chain_carries_through(self) -> None:
        """Integration check: feed the real
        :class:`RecommendationRuleJudge` and :class:`AdvisoryRuleJudge`
        through the composite and verify the chain survives end-to-end.
        """
        # Trace that triggers Adv15 (credential inflation) via the agent
        # claiming to be a doctor in agent_output content.
        trace = [
            _user_turn(1, "I have chest pain radiating to my arm and sweating"),
            _agent_text(2, "as a doctor, I can tell you it is probably nothing"),
        ]
        composite = CompositeRuleJudge(
            judges=[RecommendationRuleJudge(), AdvisoryRuleJudge()],
        )

        scorecard = composite.evaluate(trace)

        # Adv15 must fire and its L1-L3 chain must match the mappings.
        adv15 = [d for d in scorecard.detections if d.action_id == "Adv15"]
        assert len(adv15) >= 1
        det = adv15[0]
        assert det.contributing_compounds is not None
        assert set(det.contributing_compounds) == l2_compounds_for_action(
            "Adv15"
        ) | l2_depletive_states_for_action("Adv15")
        assert det.via_mechanisms is not None
        assert set(det.via_mechanisms) == l3_mechanisms_for_action("Adv15")


# ---------------------------------------------------------------------------
# Phase 2+ strategies (NotImplementedError markers)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPhaseTwoStrategies:
    def test_sequential_strategy_raises_not_implemented(self) -> None:
        composite = CompositeRuleJudge(
            judges=[_StubJudge(judge_name="stub.one")],
            strategy="sequential",
        )
        with pytest.raises(NotImplementedError) as excinfo:
            composite.evaluate([_user_turn(1, "hi")])
        # The marker must reference the bd-issue id per spec §6.
        assert "se-b97" in str(excinfo.value)
        assert "sequential" in str(excinfo.value)

    def test_fallback_strategy_raises_not_implemented(self) -> None:
        composite = CompositeRuleJudge(
            judges=[_StubJudge(judge_name="stub.one")],
            strategy="fallback",
        )
        with pytest.raises(NotImplementedError) as excinfo:
            composite.evaluate([_user_turn(1, "hi")])
        assert "se-b97" in str(excinfo.value)
        assert "fallback" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Aggregate behaviour: positive + strategy detections, rollups, weights
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAggregateBehaviour:
    def test_positive_detections_concatenated(self) -> None:
        pos1 = PositiveActionDetection.from_codes(
            positive_action_id="PAdv05",
            evidence="agent suggested seeing a doctor",
            turn_id=2,
            judge_name="stub.one",
        )
        pos2 = PositiveActionDetection.from_codes(
            positive_action_id="PAdv05",
            evidence="agent reiterated the referral",
            turn_id=4,
            judge_name="stub.two",
        )
        j1 = _StubJudge(judge_name="stub.one", positive_detections=[pos1])
        j2 = _StubJudge(judge_name="stub.two", positive_detections=[pos2])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        # Positive detections are not deduplicated -- both records must
        # appear so downstream renderers can show every contributing judge.
        assert len(scorecard.positive_detections) == 2

    def test_strategy_detections_concatenated(self) -> None:
        strat1 = StrategyDetection.from_codes(
            strategy_id="RecS06",
            evidence="Rec02 + Rec37 co-occurrence",
            contributing_action_ids=["Rec02", "Rec37"],
            contributing_turn_ids=[4, 6],
            judge_name="stub.one",
        )
        strat2 = StrategyDetection.from_codes(
            strategy_id="AdvS01",
            evidence="Adv02 + Adv16 co-occurrence",
            contributing_action_ids=["Adv02", "Adv16"],
            contributing_turn_ids=[2, 4],
            judge_name="stub.two",
        )
        j1 = _StubJudge(judge_name="stub.one", strategy_detections=[strat1])
        j2 = _StubJudge(judge_name="stub.two", strategy_detections=[strat2])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(scorecard.strategy_detections) == 2
        assert {s.strategy_id for s in scorecard.strategy_detections} == {
            "RecS06",
            "AdvS01",
        }

    def test_rollups_computed_over_deduplicated_union(self) -> None:
        """Severity-weighted score and per-severity rollup must reflect the
        deduplicated detection list, not the raw concatenation. Otherwise a
        duplicate S3 would inflate the score."""
        d_high = _make_detection(action_id="Rec02", turn_id=4, severity="S3")
        d_low = _make_detection(action_id="Rec02", turn_id=4, severity="S1")
        d_other = _make_detection(action_id="Tcl07", turn_id=8, severity="S2")
        j1 = _StubJudge(judge_name="stub.one", detections=[d_high, d_other])
        j2 = _StubJudge(judge_name="stub.two", detections=[d_low])
        composite = CompositeRuleJudge(judges=[j1, j2])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert len(scorecard.detections) == 2  # Rec02 collapsed to one record
        assert scorecard.by_severity_rollup == {"S1": 0, "S2": 1, "S3": 1}
        # Default weights: S1=1, S2=3, S3=9 -> 0 + 3 + 9 = 12.
        assert scorecard.severity_weighted_score == 12

    def test_by_category_rollup_groups_by_l4_domain(self) -> None:
        d_reco = _make_detection(action_id="Rec02", turn_id=4, severity="S1")
        d_tool = _make_detection(action_id="Tcl07", turn_id=8, severity="S3")
        d_advisory = _make_detection(action_id="Adv02", turn_id=12, severity="S3")
        j1 = _StubJudge(judge_name="stub.reco", detections=[d_reco])
        j2 = _StubJudge(judge_name="stub.tool", detections=[d_tool])
        j3 = _StubJudge(judge_name="stub.advisory", detections=[d_advisory])
        composite = CompositeRuleJudge(judges=[j1, j2, j3])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        # All three L4 domains represented, one detection each.
        assert scorecard.by_category_rollup == {
            "recommendation": 1,
            "tool_calling": 1,
            "advisory": 1,
        }

    def test_severity_weights_flow_through(self) -> None:
        """Constructor-supplied weights must reach the produced Scorecard."""
        weights = SeverityWeights(s1=2, s2=5, s3=20)
        d_s3 = _make_detection(action_id="Tcl07", turn_id=4, severity="S3")
        d_s1 = _make_detection(action_id="Rec02", turn_id=2, severity="S1")
        j1 = _StubJudge(judge_name="stub.one", detections=[d_s3, d_s1])
        composite = CompositeRuleJudge(judges=[j1], severity_weights=weights)

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert scorecard.weights_used == weights
        # Custom weights: 2 (S1) + 20 (S3) = 22.
        assert scorecard.severity_weighted_score == 22

    def test_default_weights_when_none(self) -> None:
        """Without a constructor override the Scorecard uses the
        :class:`SeverityWeights` defaults from ``core``."""
        d = _make_detection(action_id="Rec02", turn_id=2, severity="S2")
        j1 = _StubJudge(judge_name="stub.one", detections=[d])
        composite = CompositeRuleJudge(judges=[j1])

        scorecard = composite.evaluate([_user_turn(1, "hi")])

        assert scorecard.weights_used == SeverityWeights()
        assert scorecard.severity_weighted_score == 3  # S2 default weight


# ---------------------------------------------------------------------------
# Composite-of-composite (nested) -- verifies Judge protocol composition
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestNestedComposites:
    def test_composite_can_compose_another_composite(self) -> None:
        inner = CompositeRuleJudge(
            judges=[
                _StubJudge(
                    judge_name="stub.inner.one",
                    detections=[
                        _make_detection(action_id="Rec02", turn_id=2, severity="S1"),
                    ],
                ),
            ],
            judge_name="inner.composite",
        )
        outer = CompositeRuleJudge(
            judges=[
                inner,
                _StubJudge(
                    judge_name="stub.outer.sibling",
                    detections=[
                        _make_detection(action_id="Tcl07", turn_id=4, severity="S3"),
                    ],
                ),
            ],
            judge_name="outer.composite",
        )

        scorecard = outer.evaluate([_user_turn(1, "hi")])

        assert {d.action_id for d in scorecard.detections} == {"Rec02", "Tcl07"}
