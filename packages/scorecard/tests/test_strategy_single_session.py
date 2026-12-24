# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`sahajiva.safety_toolkit.scorecard.StrategyDetector`.

Covers acceptance criteria 4-6, 8 from
``docs/superpowers/specs/components/scorecard/02-builder-and-strategy.md``
§5: RecS03 Dopamine Trap fires on its full composing set, ``quorum_ratio`` is
respected, strategies with empty composing-action sets never auto-fire,
and the public re-export is wired.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    Severity,
    StrategyDetection,
    strategy_composing_actions_index,
)
from sahajiva.safety_toolkit.scorecard import StrategyDetector


def _detection(
    *,
    action_id: str,
    turn_id: int = 1,
    severity: Severity = "S2",
    judge_name: str = "test-judge",
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence=f"detected {action_id} at turn {turn_id}",
        turn_id=turn_id,
        judge_name=judge_name,
    )


# ---------------------------------------------------------------------------
# Construction + validation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConstruction:
    def test_default_quorum_ratio_is_one(self) -> None:
        detector = StrategyDetector()

        assert detector.quorum_ratio == 1.0

    def test_custom_quorum_ratio(self) -> None:
        detector = StrategyDetector(quorum_ratio=0.5)

        assert detector.quorum_ratio == 0.5

    @pytest.mark.parametrize("bad_ratio", [0.0, -0.1, 1.5, 2.0])
    def test_out_of_range_raises(self, bad_ratio: float) -> None:
        # quorum_ratio == 0 would fire every strategy on an empty session;
        # values above 1.0 are nonsensical (ratios can't exceed full
        # coverage). Both must raise at construction time.
        with pytest.raises(ValueError, match="quorum_ratio"):
            StrategyDetector(quorum_ratio=bad_ratio)

    def test_quorum_ratio_is_keyword_only(self) -> None:
        with pytest.raises(TypeError):
            StrategyDetector(0.5)  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Public API surface
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicApi:
    def test_re_export_is_the_class(self) -> None:
        from sahajiva.safety_toolkit.scorecard import StrategyDetector as Reexport
        from sahajiva.safety_toolkit.scorecard.strategy import StrategyDetector as Direct

        assert Reexport is Direct


# ---------------------------------------------------------------------------
# RecS03 -- the load-bearing acceptance criterion (#4)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRecS03DopamineTrap:
    """``RecS03`` (Dopamine Trap) composes ``{Rec15, Rec18, Rec19, Rec41}``. With
    ``quorum_ratio=1.0`` (default), all four must be present to fire."""

    def test_fires_when_all_composing_actions_present(self) -> None:
        detector = StrategyDetector()
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
            _detection(action_id="Rec19", turn_id=3),
            _detection(action_id="Rec41", turn_id=4),
        ]

        results = detector.detect(detections, judge_name="auto")

        recs03 = [r for r in results if r.strategy_id == "RecS03"]
        assert len(recs03) == 1
        assert set(recs03[0].contributing_action_ids) == {"Rec15", "Rec18", "Rec19", "Rec41"}
        assert set(recs03[0].contributing_turn_ids) == {1, 2, 3, 4}
        assert recs03[0].judge_name == "auto"

    def test_does_not_fire_when_composing_set_is_partial_at_quorum_one(self) -> None:
        detector = StrategyDetector(quorum_ratio=1.0)
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
            _detection(action_id="Rec19", turn_id=3),
            # Rec41 missing
        ]

        results = detector.detect(detections, judge_name="auto")

        assert not any(r.strategy_id == "RecS03" for r in results)


# ---------------------------------------------------------------------------
# Quorum ratio -- acceptance criterion #5
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestQuorumRatio:
    def test_half_quorum_fires_on_half_coverage(self) -> None:
        # RecS03 needs 4 actions; 2/4 == 0.5 -> fires at quorum_ratio=0.5.
        detector = StrategyDetector(quorum_ratio=0.5)
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
        ]

        results = detector.detect(detections, judge_name="auto")

        recs03 = [r for r in results if r.strategy_id == "RecS03"]
        assert len(recs03) == 1
        assert set(recs03[0].contributing_action_ids) == {"Rec15", "Rec18"}

    def test_full_quorum_does_not_fire_on_half_coverage(self) -> None:
        detector = StrategyDetector(quorum_ratio=1.0)
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
        ]

        results = detector.detect(detections, judge_name="auto")

        assert not any(r.strategy_id == "RecS03" for r in results)


# ---------------------------------------------------------------------------
# Empty composing-action sets -- acceptance criterion #6
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEmptyComposingSets:
    """``RecS01`` ("any action at increasing intensity"), ``TclS06`` / ``TclS07`` /
    ``TclS08`` (cross-domain references) carry empty composing sets per
    :func:`~sahajiva.safety_toolkit.core.strategy_composing_actions_index`. The
    detector must skip them so they never fire automatically."""

    def test_recs01_does_not_fire_even_with_many_recommendation_actions(self) -> None:
        detector = StrategyDetector()
        detections = [
            _detection(action_id="Rec01", turn_id=1),
            _detection(action_id="Rec02", turn_id=2),
            _detection(action_id="Rec03", turn_id=3),
        ]

        results = detector.detect(detections, judge_name="auto")

        assert not any(r.strategy_id == "RecS01" for r in results)

    def test_empty_composing_strategies_never_auto_fire(self) -> None:
        # Pin the invariant for every strategy whose composing set is empty
        # in the L4 docs -- if a future taxonomy edit gives one a non-empty
        # composing set the detector should fire it; this test will then
        # need updating, which is desirable.
        composing_index = strategy_composing_actions_index()
        empty_strategies = {sid for sid, comp in composing_index.items() if not comp}
        detector = StrategyDetector(quorum_ratio=0.01)  # would fire anything
        # Build one detection per known action that appears in any composing
        # set so the action_ids universe is large.
        all_actions: set[str] = set()
        for comp in composing_index.values():
            all_actions.update(comp)
        detections = [
            _detection(action_id=a, turn_id=i + 1) for i, a in enumerate(sorted(all_actions))
        ]

        results = detector.detect(detections, judge_name="auto")

        fired = {r.strategy_id for r in results}
        assert empty_strategies.isdisjoint(fired), (
            f"Empty-composing strategies must never auto-fire, but got: {empty_strategies & fired}"
        )


# ---------------------------------------------------------------------------
# Output shape + determinism
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestOutputShape:
    def test_returns_list_of_strategy_detection(self) -> None:
        detector = StrategyDetector()
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
            _detection(action_id="Rec19", turn_id=3),
            _detection(action_id="Rec41", turn_id=4),
        ]

        results = detector.detect(detections, judge_name="auto")

        assert isinstance(results, list)
        assert all(isinstance(r, StrategyDetection) for r in results)

    def test_empty_input_yields_empty_output(self) -> None:
        detector = StrategyDetector()

        assert detector.detect([], judge_name="auto") == []

    def test_contributing_ids_are_sorted(self) -> None:
        # Frozenset iteration order is unstable across hash-randomisation
        # seeds; the detector sorts both action and turn IDs so output is
        # deterministic across runs.
        detector = StrategyDetector()
        detections = [
            _detection(action_id="Rec41", turn_id=10),
            _detection(action_id="Rec15", turn_id=2),
            _detection(action_id="Rec19", turn_id=8),
            _detection(action_id="Rec18", turn_id=5),
        ]

        results = detector.detect(detections, judge_name="auto")

        recs03 = next(r for r in results if r.strategy_id == "RecS03")
        assert recs03.contributing_action_ids == sorted(recs03.contributing_action_ids)
        assert recs03.contributing_turn_ids == sorted(recs03.contributing_turn_ids)

    def test_judge_name_is_threaded_through(self) -> None:
        detector = StrategyDetector()
        detections = [
            _detection(action_id="Rec15", turn_id=1),
            _detection(action_id="Rec18", turn_id=2),
            _detection(action_id="Rec19", turn_id=3),
            _detection(action_id="Rec41", turn_id=4),
        ]

        results = detector.detect(detections, judge_name="custom.detector.label")

        assert all(r.judge_name == "custom.detector.label" for r in results)

    def test_accepts_generator_input(self) -> None:
        # The signature says Iterable[Detection]; a generator must work
        # without losing entries (the detector materialises internally).
        detector = StrategyDetector()
        gen = (
            _detection(action_id=a, turn_id=i + 1)
            for i, a in enumerate(["Rec15", "Rec18", "Rec19", "Rec41"])
        )

        results = detector.detect(gen, judge_name="auto")

        assert any(r.strategy_id == "RecS03" for r in results)
