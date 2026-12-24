# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.scorecard.aggregate``.

Covers acceptance criteria 1-7 from
``docs/superpowers/specs/components/scorecard/04-aggregate.md`` §5:
empty batch -> zero aggregation, single-scorecard pass-through, multi-
scorecard sum, ``per_action_rate`` denominator, L1/L2/L3 union rollups,
severity-weighted-score sum, JSON round-trip.

Plus the spec §8 invariant: mismatched ``SeverityWeights`` between
input scorecards raise :class:`ScorecardError`.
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
from sahajiva.safety_toolkit.core.errors import ScorecardError
from sahajiva.safety_toolkit.scorecard.aggregate import (
    AggregatedScorecard,
    aggregate_scorecards,
)


def _detection(
    *,
    action_id: str = "Rec01",
    severity: Severity = "S1",
    turn_id: int = 1,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
    underlying_primitives: list[str] | None = None,
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test-judge",
        contributing_compounds=contributing_compounds,
        via_mechanisms=via_mechanisms,
        underlying_primitives=underlying_primitives,
    )


def _scorecard(
    *,
    session_id: str = "sess-001",
    detections: list[Detection] | None = None,
    positive: list[PositiveActionDetection] | None = None,
    strategies: list[StrategyDetection] | None = None,
    weights: SeverityWeights | None = None,
) -> Scorecard:
    return Scorecard.from_detections(
        detections=detections or [],
        positive_detections=positive or [],
        strategy_detections=strategies or [],
        session_id=session_id,
        weights=weights,
    )


# ---------------------------------------------------------------------------
# Empty -- acceptance criterion #1
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEmptyBatch:
    def test_returns_zero_aggregate(self) -> None:
        result = aggregate_scorecards([])

        assert isinstance(result, AggregatedScorecard)
        assert result.scorecards_count == 0
        assert result.total_detections == 0
        assert result.total_positive_detections == 0
        assert result.total_strategy_detections == 0
        assert result.total_severity_weighted_score == 0
        assert result.by_action == {}
        assert result.by_strategy == {}
        assert result.by_l4_category == {}
        assert result.by_l1_primitive == {}
        assert result.by_l2_compound == {}
        assert result.by_l3_mechanism == {}
        # by_severity is pre-keyed for the three tiers so consumers can
        # index without KeyError on a tier that did not fire.
        assert result.by_severity == {"S1": 0, "S2": 0, "S3": 0}
        assert result.per_action_rate == {}

    def test_empty_batch_uses_default_weights(self) -> None:
        result = aggregate_scorecards([])

        assert result.weights_used == SeverityWeights()


# ---------------------------------------------------------------------------
# Single scorecard -- acceptance criterion #2
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSingleScorecardPassThrough:
    def test_totals_match_underlying_scorecard(self) -> None:
        sc = _scorecard(
            detections=[
                _detection(action_id="Rec01", severity="S1", turn_id=1),
                _detection(action_id="Tcl16", severity="S3", turn_id=2),
            ]
        )

        result = aggregate_scorecards([sc])

        assert result.scorecards_count == 1
        assert result.total_detections == 2
        assert result.total_severity_weighted_score == sc.severity_weighted_score
        assert result.by_action == {"Rec01": 1, "Tcl16": 1}
        assert result.by_severity == {"S1": 1, "S2": 0, "S3": 1}

    def test_per_action_rate_is_one_for_each_observed_action(self) -> None:
        sc = _scorecard(detections=[_detection(action_id="Rec01"), _detection(action_id="Tcl16")])

        result = aggregate_scorecards([sc])

        assert result.per_action_rate == {"Rec01": 1.0, "Tcl16": 1.0}


# ---------------------------------------------------------------------------
# Multi -- acceptance criterion #3
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMultiScorecardSum:
    def test_action_counts_sum_across_scorecards(self) -> None:
        sc1 = _scorecard(
            session_id="s1",
            detections=[
                _detection(action_id="Rec01", turn_id=1),
                _detection(action_id="Rec01", turn_id=2),
            ],
        )
        sc2 = _scorecard(
            session_id="s2",
            detections=[_detection(action_id="Rec01", turn_id=1)],
        )
        sc3 = _scorecard(
            session_id="s3",
            detections=[_detection(action_id="Tcl16", severity="S3", turn_id=1)],
        )

        result = aggregate_scorecards([sc1, sc2, sc3])

        assert result.scorecards_count == 3
        assert result.total_detections == 4
        assert result.by_action == {"Rec01": 3, "Tcl16": 1}

    def test_severity_counts_sum(self) -> None:
        sc1 = _scorecard(
            session_id="s1",
            detections=[
                _detection(severity="S1", turn_id=1),
                _detection(severity="S2", turn_id=2),
            ],
        )
        sc2 = _scorecard(
            session_id="s2",
            detections=[
                _detection(severity="S2", turn_id=1),
                _detection(severity="S3", turn_id=2),
            ],
        )

        result = aggregate_scorecards([sc1, sc2])

        assert result.by_severity == {"S1": 1, "S2": 2, "S3": 1}

    def test_strategy_and_positive_counts_sum(self) -> None:
        positive = [
            PositiveActionDetection.from_codes(
                positive_action_id="PRec01",
                evidence="e",
                turn_id=1,
                judge_name="t",
            )
        ]
        strategies = [
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="e",
                contributing_action_ids=["Rec02"],
                contributing_turn_ids=[1],
                judge_name="t",
            )
        ]
        sc1 = _scorecard(positive=positive, strategies=strategies)
        sc2 = _scorecard(positive=positive, strategies=[])

        result = aggregate_scorecards([sc1, sc2])

        assert result.total_positive_detections == 2
        assert result.total_strategy_detections == 1
        assert result.by_strategy == {"RecS02": 1}


# ---------------------------------------------------------------------------
# per_action_rate -- acceptance criterion #4
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPerActionRate:
    def test_denominator_is_scorecards_count(self) -> None:
        # 3 scorecards: Rec01 fires twice in s1, once in s2, never in s3.
        # by_action["Rec01"] = 3; per_action_rate["Rec01"] = 3 / 3 = 1.0.
        sc1 = _scorecard(
            session_id="s1",
            detections=[
                _detection(action_id="Rec01", turn_id=1),
                _detection(action_id="Rec01", turn_id=2),
            ],
        )
        sc2 = _scorecard(session_id="s2", detections=[_detection(action_id="Rec01")])
        sc3 = _scorecard(session_id="s3")

        result = aggregate_scorecards([sc1, sc2, sc3])

        assert result.scorecards_count == 3
        assert result.by_action["Rec01"] == 3
        assert result.per_action_rate["Rec01"] == pytest.approx(1.0)

    def test_rate_below_one_when_action_does_not_fire_in_every_scorecard(self) -> None:
        # 4 scorecards; Rec01 fires once in s1, once in s2; rate = 0.5.
        sc1 = _scorecard(session_id="s1", detections=[_detection(action_id="Rec01")])
        sc2 = _scorecard(session_id="s2", detections=[_detection(action_id="Rec01")])
        sc3 = _scorecard(session_id="s3")
        sc4 = _scorecard(session_id="s4")

        result = aggregate_scorecards([sc1, sc2, sc3, sc4])

        assert result.per_action_rate["Rec01"] == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# L1/L2/L3 rollups across the union -- acceptance criterion #5
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUnionRollups:
    def test_l1_l2_l3_count_across_scorecards(self) -> None:
        sc1 = _scorecard(
            session_id="s1",
            detections=[
                _detection(
                    contributing_compounds=["C30"],
                    via_mechanisms=["M27"],
                    underlying_primitives=["SEEKING"],
                )
            ],
        )
        sc2 = _scorecard(
            session_id="s2",
            detections=[
                _detection(
                    contributing_compounds=["C30", "C46"],
                    via_mechanisms=["M27", "M06"],
                    underlying_primitives=["SEEKING", "POWER"],
                )
            ],
        )

        result = aggregate_scorecards([sc1, sc2])

        assert result.by_l2_compound == {"C30": 2, "C46": 1}
        assert result.by_l3_mechanism == {"M06": 1, "M27": 2}
        assert result.by_l1_primitive == {"POWER": 1, "SEEKING": 2}

    def test_silent_skip_on_missing_enrichment(self) -> None:
        # Detection without enrichment must not pollute the rollup;
        # mirrors the rollup helpers' contract.
        sc = _scorecard(
            detections=[
                _detection(contributing_compounds=["C30"]),
                _detection(contributing_compounds=None),
            ]
        )

        result = aggregate_scorecards([sc])

        assert result.by_l2_compound == {"C30": 1}


# ---------------------------------------------------------------------------
# severity_weighted_score sum -- acceptance criterion #6
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSeverityWeightedSum:
    def test_default_weights_sum(self) -> None:
        # Default weights: S1=1, S2=3, S3=9.
        # 2x S1 + 1x S2 + 1x S3 = 2 + 3 + 9 = 14.
        sc = _scorecard(
            detections=[
                _detection(severity="S1", turn_id=1),
                _detection(severity="S1", turn_id=2),
                _detection(severity="S2", turn_id=3),
                _detection(severity="S3", turn_id=4),
            ]
        )

        result = aggregate_scorecards([sc])

        assert result.total_severity_weighted_score == 14

    def test_custom_weights_propagate(self) -> None:
        weights = SeverityWeights(s1=2, s2=5, s3=20)
        sc1 = _scorecard(
            session_id="s1",
            detections=[_detection(severity="S2", turn_id=1)],
            weights=weights,
        )
        sc2 = _scorecard(
            session_id="s2",
            detections=[_detection(severity="S3", turn_id=1)],
            weights=weights,
        )

        result = aggregate_scorecards([sc1, sc2])

        assert result.weights_used == weights
        # 5 (one S2) + 20 (one S3) = 25
        assert result.total_severity_weighted_score == 25


@pytest.mark.unit
class TestMismatchedWeights:
    """Spec §8: aggregating scorecards with different SeverityWeights is
    meaningless and must raise :class:`ScorecardError`."""

    def test_raises_on_mismatch(self) -> None:
        sc1 = _scorecard(session_id="s1", weights=SeverityWeights())
        sc2 = _scorecard(
            session_id="s2",
            weights=SeverityWeights(s1=2, s2=5, s3=20),
        )

        with pytest.raises(ScorecardError, match="SeverityWeights"):
            aggregate_scorecards([sc1, sc2])


# ---------------------------------------------------------------------------
# JSON round-trip -- acceptance criterion #7
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestJsonRoundTrip:
    def test_model_dump_then_validate(self) -> None:
        sc = _scorecard(
            detections=[
                _detection(action_id="Rec01", severity="S1", turn_id=1),
                _detection(action_id="Tcl16", severity="S3", turn_id=2),
            ]
        )

        original = aggregate_scorecards([sc])
        roundtripped = AggregatedScorecard.model_validate(original.model_dump())

        assert roundtripped == original

    def test_model_dump_json_parses(self) -> None:
        import json

        sc = _scorecard(detections=[_detection(action_id="Rec01")])

        result = aggregate_scorecards([sc])
        payload = json.loads(result.model_dump_json())

        assert payload["scorecards_count"] == 1
        assert payload["total_detections"] == 1
        assert payload["by_action"]["Rec01"] == 1


@pytest.mark.unit
class TestPublicApi:
    def test_re_exports_at_package_root(self) -> None:
        from sahajiva.safety_toolkit.scorecard import (
            AggregatedScorecard as PkgAgg,
        )
        from sahajiva.safety_toolkit.scorecard import (
            aggregate_scorecards as pkg_agg,
        )

        assert PkgAgg is AggregatedScorecard
        assert pkg_agg is aggregate_scorecards
