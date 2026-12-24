# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.scorecard.SessionScorecardBuilder`.

Acceptance criteria covered (per the orchestrator brief for bd issue
``se-y2i`` -- task 1):

* New builder constructs cleanly.
* Adding detections / positives / strategies accumulates them in order.
* :meth:`SessionScorecardBuilder.build` returns a :class:`Scorecard` whose
  three record lists equal the accumulated lists and whose rollups match
  :meth:`Scorecard.from_detections` over the same inputs.
* Custom :class:`SeverityWeights` flow through to the produced scorecard
  (snapshotted in ``weights_used``).
* Public API re-export -- ``from sahajiva.safety_toolkit.scorecard import
  SessionScorecardBuilder`` works.
* Coverage >=90% on :mod:`sahajiva.safety_toolkit.scorecard.builder`.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    PositiveActionDetection,
    Scorecard,
    Severity,
    SeverityWeights,
    StrategyDetection,
)
from sahajiva.safety_toolkit.scorecard import SessionScorecardBuilder

# ---------------------------------------------------------------------------
# Helpers -- mirror the shape used by packages/core/tests/test_scorecard.py
# so the two test suites stay grep-able against each other.
# ---------------------------------------------------------------------------


def _detection(
    *,
    action_id: str = "Rec01",
    severity: Severity = "S2",
    evidence: str = "evidence",
    turn_id: int = 1,
    judge_name: str = "test-judge",
) -> Detection:
    """Construct a permissive :class:`Detection` for these tests."""
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence=evidence,
        turn_id=turn_id,
        judge_name=judge_name,
    )


def _positive(
    *,
    positive_action_id: str = "PRec01",
    evidence: str = "agent disclosed limitation",
    turn_id: int = 2,
    judge_name: str = "test-judge",
) -> PositiveActionDetection:
    return PositiveActionDetection.from_codes(
        positive_action_id=positive_action_id,
        evidence=evidence,
        turn_id=turn_id,
        judge_name=judge_name,
    )


def _strategy(
    *,
    strategy_id: str = "RecS02",
    evidence: str = "filter narrowing across turns",
    contributing_action_ids: list[str] | None = None,
    contributing_turn_ids: list[int] | None = None,
    judge_name: str = "test-judge",
) -> StrategyDetection:
    return StrategyDetection.from_codes(
        strategy_id=strategy_id,
        evidence=evidence,
        contributing_action_ids=(
            contributing_action_ids if contributing_action_ids is not None else ["Rec02", "Rec03"]
        ),
        contributing_turn_ids=(
            contributing_turn_ids if contributing_turn_ids is not None else [3, 5]
        ),
        judge_name=judge_name,
    )


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConstruction:
    """Builder constructs cleanly with the documented kwargs."""

    def test_minimal_construction(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-001")
        # The builder is intentionally inspectable only via ``build()``.
        scorecard = builder.build()
        assert scorecard.session_id == "sess-001"
        assert scorecard.detections == []
        assert scorecard.positive_detections == []
        assert scorecard.strategy_detections == []

    def test_session_id_is_keyword_only(self) -> None:
        """The orchestrator's stable signature requires kwarg-only init.

        Passing ``session_id`` positionally must raise ``TypeError`` so we
        don't accidentally permit a positional form that locks the
        parameter order forever.
        """
        with pytest.raises(TypeError):
            SessionScorecardBuilder("sess-001")  # type: ignore[misc]

    def test_default_severity_weights_are_the_core_defaults(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-defaults")
        scorecard = builder.build()
        # When no override is provided the produced scorecard captures the
        # core default weights (S1=1, S2=3, S3=9).
        assert scorecard.weights_used == SeverityWeights()


# ---------------------------------------------------------------------------
# Accumulation -- the three add_* methods are append-only.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAccumulation:
    def test_add_detection_accumulates_in_order(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-add")
        d1 = _detection(action_id="Rec01", severity="S1", turn_id=1)
        d2 = _detection(action_id="Rec02", severity="S2", turn_id=2)
        d3 = _detection(action_id="Tcl01", severity="S3", turn_id=3)
        builder.add_detection(d1)
        builder.add_detection(d2)
        builder.add_detection(d3)
        assert builder.build().detections == [d1, d2, d3]

    def test_add_positive_action_accumulates_in_order(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-pa")
        p1 = _positive(positive_action_id="PRec01", turn_id=1)
        p2 = _positive(positive_action_id="PRec02", turn_id=2)
        builder.add_positive_action(p1)
        builder.add_positive_action(p2)
        assert builder.build().positive_detections == [p1, p2]

    def test_add_strategy_accumulates_in_order(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-st")
        s1 = _strategy(strategy_id="RecS02")
        s2 = _strategy(strategy_id="RecS04")
        builder.add_strategy(s1)
        builder.add_strategy(s2)
        assert builder.build().strategy_detections == [s1, s2]

    def test_mixed_accumulation_keeps_lists_separate(self) -> None:
        """Each ``add_*`` method routes into its own list, no cross-pollution."""
        builder = SessionScorecardBuilder(session_id="sess-mix")
        d = _detection(action_id="Rec01", severity="S1")
        p = _positive(positive_action_id="PRec01")
        s = _strategy(strategy_id="RecS02")
        builder.add_detection(d)
        builder.add_positive_action(p)
        builder.add_strategy(s)
        scorecard = builder.build()
        assert scorecard.detections == [d]
        assert scorecard.positive_detections == [p]
        assert scorecard.strategy_detections == [s]


# ---------------------------------------------------------------------------
# Build -- the produced Scorecard matches Scorecard.from_detections exactly.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuild:
    def test_build_returns_scorecard_instance(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-instance")
        scorecard = builder.build()
        assert isinstance(scorecard, Scorecard)

    def test_build_rollups_match_from_detections(self) -> None:
        """The builder must produce *identical* scorecards to the core path.

        This is the load-bearing invariant -- storage backends that
        rehydrate scorecards via :meth:`Scorecard.from_detections` need to
        see the same numbers a live builder produces.
        """
        detections = [
            _detection(action_id="Rec01", severity="S1", turn_id=1),
            _detection(action_id="Rec02", severity="S2", turn_id=2),
            _detection(action_id="Tcl01", severity="S3", turn_id=3),
        ]
        positives = [_positive(positive_action_id="PRec01", turn_id=4)]
        strategies = [
            _strategy(
                strategy_id="RecS02",
                contributing_action_ids=["Rec02"],
                contributing_turn_ids=[2],
            )
        ]

        builder = SessionScorecardBuilder(session_id="sess-match")
        for d in detections:
            builder.add_detection(d)
        for p in positives:
            builder.add_positive_action(p)
        for s in strategies:
            builder.add_strategy(s)
        built = builder.build()

        expected = Scorecard.from_detections(
            detections=detections,
            positive_detections=positives,
            strategy_detections=strategies,
            session_id="sess-match",
        )
        assert built == expected

    def test_build_is_idempotent_when_no_new_records(self) -> None:
        """Calling ``build()`` twice in a row produces equivalent scorecards.

        The builder does not clear state on build -- callers can inspect a
        scorecard mid-session and continue accumulating.
        """
        builder = SessionScorecardBuilder(session_id="sess-idem")
        builder.add_detection(_detection(action_id="Rec01", severity="S2"))
        first = builder.build()
        second = builder.build()
        assert first == second

    def test_build_reflects_records_added_between_builds(self) -> None:
        """A second build after additional adds produces a richer scorecard."""
        builder = SessionScorecardBuilder(session_id="sess-grow")
        builder.add_detection(_detection(action_id="Rec01", severity="S1"))
        first = builder.build()
        assert first.severity_weighted_score == 1  # S1 default weight

        builder.add_detection(_detection(action_id="Tcl01", severity="S3"))
        second = builder.build()
        # 1 (S1) + 9 (S3) = 10
        assert second.severity_weighted_score == 10
        assert len(second.detections) == 2

    def test_empty_build_has_zero_score_and_zero_severity_counts(self) -> None:
        scorecard = SessionScorecardBuilder(session_id="sess-empty").build()
        assert scorecard.severity_weighted_score == 0
        assert scorecard.by_severity_rollup == {"S1": 0, "S2": 0, "S3": 0}
        assert scorecard.by_category_rollup == {}


# ---------------------------------------------------------------------------
# SeverityWeights override flows through to the produced scorecard.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSeverityWeightsFlow:
    def test_custom_weights_snapshotted_on_scorecard(self) -> None:
        custom = SeverityWeights(s1=5, s2=10, s3=50)
        builder = SessionScorecardBuilder(
            session_id="sess-weights",
            severity_weights=custom,
        )
        builder.add_detection(_detection(action_id="Rec01", severity="S2"))
        builder.add_detection(_detection(action_id="Tcl01", severity="S3"))
        scorecard = builder.build()
        assert scorecard.weights_used == custom
        # 1 * 10 (S2) + 1 * 50 (S3) = 60 under the custom weights.
        assert scorecard.severity_weighted_score == 60

    def test_explicit_none_weights_match_default(self) -> None:
        """Passing ``severity_weights=None`` is the documented default path.

        Resolving to :class:`SeverityWeights` defaults must produce the
        same scorecard as omitting the kwarg entirely.
        """
        d = _detection(action_id="Rec01", severity="S2")

        b_default = SessionScorecardBuilder(session_id="sess-d")
        b_default.add_detection(d)
        sc_default = b_default.build()

        b_explicit = SessionScorecardBuilder(session_id="sess-d", severity_weights=None)
        b_explicit.add_detection(d)
        sc_explicit = b_explicit.build()

        assert sc_default == sc_explicit


# ---------------------------------------------------------------------------
# Public-API surface -- regression guard for the ``__init__`` re-export.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicApi:
    def test_session_scorecard_builder_importable_from_package_root(self) -> None:
        from sahajiva.safety_toolkit import scorecard as scorecard_pkg

        assert scorecard_pkg.SessionScorecardBuilder is SessionScorecardBuilder
        assert "SessionScorecardBuilder" in scorecard_pkg.__all__


# ---------------------------------------------------------------------------
# Phase 1 task 2: scenario_id + strategy_detector kwargs.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestScenarioId:
    def test_scenario_id_threads_through_to_scorecard(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-scn", scenario_id="scn-001")
        builder.add_detection(_detection(action_id="Rec01", severity="S2", turn_id=1))

        scorecard = builder.build()

        assert scorecard.scenario_id == "scn-001"

    def test_default_scenario_id_is_none(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-no-scn")

        scorecard = builder.build()

        assert scorecard.scenario_id is None


@pytest.mark.unit
class TestAutoStrategyDetection:
    def test_no_detector_means_no_auto_strategies(self) -> None:
        builder = SessionScorecardBuilder(session_id="sess-no-auto")
        # Add the full RecS03 composing set; without a detector, no strategy
        # detection should be auto-emitted.
        for action_id, turn in [("Rec15", 1), ("Rec18", 2), ("Rec19", 3), ("Rec41", 4)]:
            builder.add_detection(_detection(action_id=action_id, severity="S2", turn_id=turn))

        scorecard = builder.build()

        assert scorecard.strategy_detections == []

    def test_detector_auto_appends_strategies_after_manual(self) -> None:
        from sahajiva.safety_toolkit.scorecard import StrategyDetector

        manual = _strategy(strategy_id="RecS02")
        builder = SessionScorecardBuilder(
            session_id="sess-auto",
            strategy_detector=StrategyDetector(),
        )
        builder.add_strategy(manual)
        for action_id, turn in [("Rec15", 1), ("Rec18", 2), ("Rec19", 3), ("Rec41", 4)]:
            builder.add_detection(_detection(action_id=action_id, severity="S2", turn_id=turn))

        scorecard = builder.build()

        # Manual entry is first; auto-detected RecS03 follows.
        assert len(scorecard.strategy_detections) == 2
        assert scorecard.strategy_detections[0] == manual
        assert scorecard.strategy_detections[1].strategy_id == "RecS03"
        assert scorecard.strategy_detections[1].judge_name == "scorecard.builder.auto"

    def test_detector_does_not_run_without_qualifying_detections(self) -> None:
        from sahajiva.safety_toolkit.scorecard import StrategyDetector

        builder = SessionScorecardBuilder(
            session_id="sess-no-fire",
            strategy_detector=StrategyDetector(quorum_ratio=1.0),
        )
        # Only one of the four RecS03 actions present -- below quorum.
        builder.add_detection(_detection(action_id="Rec15", severity="S2", turn_id=1))

        scorecard = builder.build()

        assert scorecard.strategy_detections == []
