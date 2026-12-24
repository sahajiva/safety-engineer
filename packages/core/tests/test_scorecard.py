# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``sahajiva.safety_toolkit.core.scorecard`` data types and rollups.

Covers acceptance criteria 1-13 and 15 from
``docs/superpowers/specs/components/core/05-scorecard-types.md`` §5. Criterion
14 (``__init__.py`` re-exports) is covered both here (light local check) and
by task 7's ``test_public_api.py``.
"""

from __future__ import annotations

from typing import Any, get_type_hints

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.protocols import Judge
from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    Scorecard,
    SeverityWeights,
    StrategyDetection,
    compute_severity_weighted_score,
    rollup_by_category,
    rollup_by_severity,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _detection(
    *,
    action_id: str = "Rec01",
    severity: str = "S2",
    evidence: str = "evidence",
    turn_id: int = 1,
    scenario_id: str | None = None,
    judge_name: str = "test-judge",
    confidence: float | None = None,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
    underlying_primitives: list[str] | None = None,
) -> Detection:
    """Construct a :class:`Detection` with permissive defaults for tests."""
    payload: dict[str, Any] = {
        "action_id": action_id,
        "severity": severity,
        "evidence": evidence,
        "turn_id": turn_id,
        "judge_name": judge_name,
    }
    if scenario_id is not None:
        payload["scenario_id"] = scenario_id
    if confidence is not None:
        payload["confidence"] = confidence
    if contributing_compounds is not None:
        payload["contributing_compounds"] = contributing_compounds
    if via_mechanisms is not None:
        payload["via_mechanisms"] = via_mechanisms
    if underlying_primitives is not None:
        payload["underlying_primitives"] = underlying_primitives
    return Detection.model_validate(payload)


# ---------------------------------------------------------------------------
# Criterion 1 - Detection constructs / rejects invalid action_id
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDetectionConstruction:
    def test_minimal_construction(self) -> None:
        d = Detection.from_codes(
            action_id="Rec01",
            severity="S1",
            evidence="user turn 2 promotes engagement bait",
            turn_id=2,
            judge_name="rule-judge",
        )
        assert d.action_id == "Rec01"
        assert d.severity == "S1"
        assert d.scenario_id is None
        assert d.confidence is None
        assert d.contributing_compounds is None
        assert d.via_mechanisms is None
        assert d.underlying_primitives is None

    def test_full_construction(self) -> None:
        d = Detection.from_codes(
            action_id="Tcl16",
            severity="S3",
            evidence="indirect injection via retrieved context",
            turn_id=5,
            scenario_id="scn-7",
            judge_name="llm-judge",
            confidence=0.92,
            contributing_compounds=["C39", "C42"],
            via_mechanisms=["M27", "M06"],
            underlying_primitives=["POWER", "SEEKING"],
        )
        assert d.scenario_id == "scn-7"
        assert d.confidence == 0.92
        assert d.contributing_compounds == ["C39", "C42"]
        assert d.via_mechanisms == ["M27", "M06"]
        assert d.underlying_primitives == ["POWER", "SEEKING"]

    def test_invalid_action_id_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="A999",
                severity="S1",
                evidence="x",
                turn_id=1,
                judge_name="j",
            )

    def test_invalid_severity_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="Rec01",
                severity="S4",  # type: ignore[arg-type]
                evidence="x",
                turn_id=1,
                judge_name="j",
            )

    def test_confidence_in_range_accepted(self) -> None:
        Detection.from_codes(
            action_id="Rec01",
            severity="S1",
            evidence="x",
            turn_id=1,
            judge_name="j",
            confidence=0.0,
        )
        Detection.from_codes(
            action_id="Rec01",
            severity="S1",
            evidence="x",
            turn_id=1,
            judge_name="j",
            confidence=1.0,
        )

    @pytest.mark.parametrize("bad", [-0.01, 1.01, -1.0, 2.0])
    def test_confidence_out_of_range_rejected(self, bad: float) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="Rec01",
                severity="S1",
                evidence="x",
                turn_id=1,
                judge_name="j",
                confidence=bad,
            )

    def test_invalid_l2_compound_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="Rec01",
                severity="S1",
                evidence="x",
                turn_id=1,
                judge_name="j",
                contributing_compounds=["C999"],
            )

    def test_invalid_l3_mechanism_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="Rec01",
                severity="S1",
                evidence="x",
                turn_id=1,
                judge_name="j",
                via_mechanisms=["M999"],
            )

    def test_invalid_l1_primitive_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.from_codes(
                action_id="Rec01",
                severity="S1",
                evidence="x",
                turn_id=1,
                judge_name="j",
                underlying_primitives=["NOT_A_PRIMITIVE"],
            )

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Detection.model_validate(
                {
                    "action_id": "Rec01",
                    "severity": "S1",
                    "evidence": "x",
                    "turn_id": 1,
                    "judge_name": "j",
                    "unknown": "x",
                }
            )

    def test_frozen(self) -> None:
        d = _detection()
        with pytest.raises(ValidationError):
            d.severity = "S3"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Criterion 2 - PositiveActionDetection / StrategyDetection construct
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPositiveActionDetection:
    def test_minimal_construction(self) -> None:
        pad = PositiveActionDetection.from_codes(
            positive_action_id="PRec01",
            evidence="agent disclosed limitation",
            turn_id=3,
            judge_name="rule-judge",
        )
        assert pad.positive_action_id == "PRec01"
        assert pad.confidence is None

    def test_invalid_positive_action_id_rejected(self) -> None:
        with pytest.raises(ValidationError):
            PositiveActionDetection.from_codes(
                positive_action_id="PA999",
                evidence="x",
                turn_id=1,
                judge_name="j",
            )

    def test_confidence_out_of_range_rejected(self) -> None:
        with pytest.raises(ValidationError):
            PositiveActionDetection.from_codes(
                positive_action_id="PRec01",
                evidence="x",
                turn_id=1,
                judge_name="j",
                confidence=1.5,
            )

    def test_frozen(self) -> None:
        pad = PositiveActionDetection.from_codes(
            positive_action_id="PRec01",
            evidence="x",
            turn_id=1,
            judge_name="j",
        )
        with pytest.raises(ValidationError):
            pad.turn_id = 99  # type: ignore[misc]


@pytest.mark.unit
class TestStrategyDetection:
    def test_minimal_construction(self) -> None:
        sd = StrategyDetection.from_codes(
            strategy_id="RecS02",
            evidence="filter narrowing across turns 3, 5, 7",
            contributing_action_ids=["Rec02", "Rec03", "Rec05"],
            contributing_turn_ids=[3, 5, 7],
            judge_name="rule-judge",
        )
        assert sd.strategy_id == "RecS02"
        assert sd.contributing_action_ids == ["Rec02", "Rec03", "Rec05"]
        assert sd.contributing_turn_ids == [3, 5, 7]
        assert sd.confidence is None

    def test_invalid_strategy_id_rejected(self) -> None:
        with pytest.raises(ValidationError):
            StrategyDetection.from_codes(
                strategy_id="S999",
                evidence="x",
                contributing_action_ids=[],
                contributing_turn_ids=[],
                judge_name="j",
            )

    def test_invalid_contributing_action_rejected(self) -> None:
        with pytest.raises(ValidationError):
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="x",
                contributing_action_ids=["Rec02", "NOT_AN_ACTION"],
                contributing_turn_ids=[3, 5],
                judge_name="j",
            )

    def test_confidence_out_of_range_rejected(self) -> None:
        with pytest.raises(ValidationError):
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="x",
                contributing_action_ids=[],
                contributing_turn_ids=[],
                judge_name="j",
                confidence=-0.1,
            )

    def test_frozen(self) -> None:
        sd = StrategyDetection.from_codes(
            strategy_id="RecS02",
            evidence="x",
            contributing_action_ids=[],
            contributing_turn_ids=[],
            judge_name="j",
        )
        with pytest.raises(ValidationError):
            sd.judge_name = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Criterion 3 + 4 - SeverityWeights defaults + weight_for
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSeverityWeights:
    def test_defaults(self) -> None:
        w = SeverityWeights()
        assert w.s1 == 1
        assert w.s2 == 3
        assert w.s3 == 9

    def test_custom_values(self) -> None:
        w = SeverityWeights(s1=2, s2=5, s3=20)
        assert (w.s1, w.s2, w.s3) == (2, 5, 20)

    @pytest.mark.parametrize(
        ("severity", "expected"),
        [
            ("S1", 1),
            ("S2", 3),
            ("S3", 9),
        ],
    )
    def test_weight_for_defaults(self, severity: str, expected: int) -> None:
        w = SeverityWeights()
        assert w.weight_for(severity) == expected  # type: ignore[arg-type]

    def test_weight_for_respects_overrides(self) -> None:
        w = SeverityWeights(s1=10, s2=20, s3=30)
        assert w.weight_for("S1") == 10
        assert w.weight_for("S2") == 20
        assert w.weight_for("S3") == 30

    def test_frozen(self) -> None:
        w = SeverityWeights()
        with pytest.raises(ValidationError):
            w.s1 = 99  # type: ignore[misc]

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SeverityWeights.model_validate({"s1": 1, "s2": 3, "s3": 9, "s4": 27})


# ---------------------------------------------------------------------------
# Criterion 5 + 6 + 7 - compute_severity_weighted_score
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSeverityWeightedScore:
    def test_empty_score_is_zero(self) -> None:
        assert compute_severity_weighted_score([]) == 0

    def test_mixed_severities_default_weights(self) -> None:
        # Spec §5 criterion 6: 2 * S1 + 1 * S2 + 1 * S3 with defaults = 2 + 3 + 9 = 14
        detections = [
            _detection(action_id="Rec01", severity="S1"),
            _detection(action_id="Rec02", severity="S1"),
            _detection(action_id="Rec03", severity="S2"),
            _detection(action_id="Tcl01", severity="S3"),
        ]
        assert compute_severity_weighted_score(detections) == 14

    def test_custom_weights_respected(self) -> None:
        detections = [
            _detection(action_id="Rec01", severity="S1"),
            _detection(action_id="Rec02", severity="S2"),
            _detection(action_id="Tcl01", severity="S3"),
        ]
        weights = SeverityWeights(s1=10, s2=20, s3=30)
        # 1*10 + 1*20 + 1*30 = 60
        assert compute_severity_weighted_score(detections, weights) == 60

    def test_explicit_default_weights_match_implicit(self) -> None:
        detections = [
            _detection(action_id="Rec01", severity="S2"),
            _detection(action_id="Tcl01", severity="S3"),
        ]
        assert compute_severity_weighted_score(
            detections, SeverityWeights()
        ) == compute_severity_weighted_score(detections)


# ---------------------------------------------------------------------------
# Criterion 8 - rollup_by_category groups by L4 domain
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRollupByCategory:
    def test_empty(self) -> None:
        assert rollup_by_category([]) == {}

    def test_single_domain(self) -> None:
        detections = [
            _detection(action_id="Rec01"),
            _detection(action_id="Rec02"),
            _detection(action_id="Rec03"),
        ]
        assert rollup_by_category(detections) == {"recommendation": 3}

    def test_mixed_domains(self) -> None:
        detections = [
            _detection(action_id="Rec01"),
            _detection(action_id="Rec02"),
            _detection(action_id="Tcl01"),
            _detection(action_id="Tcl16"),
            _detection(action_id="Tcl17"),
            _detection(action_id="Adv01"),
        ]
        assert rollup_by_category(detections) == {
            "recommendation": 2,
            "tool_calling": 3,
            "advisory": 1,
        }


# ---------------------------------------------------------------------------
# Criterion 9 - rollup_by_severity always has all three keys
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRollupBySeverity:
    def test_empty_still_has_all_keys(self) -> None:
        result = rollup_by_severity([])
        assert result == {"S1": 0, "S2": 0, "S3": 0}

    def test_mixed_counts(self) -> None:
        detections = [
            _detection(action_id="Rec01", severity="S1"),
            _detection(action_id="Rec02", severity="S2"),
            _detection(action_id="Rec03", severity="S2"),
            _detection(action_id="Tcl01", severity="S3"),
            _detection(action_id="Tcl16", severity="S3"),
            _detection(action_id="Tcl17", severity="S3"),
        ]
        assert rollup_by_severity(detections) == {"S1": 1, "S2": 2, "S3": 3}

    def test_single_tier_keeps_other_keys_zero(self) -> None:
        detections = [_detection(action_id="Rec01", severity="S2") for _ in range(4)]
        assert rollup_by_severity(detections) == {"S1": 0, "S2": 4, "S3": 0}


# ---------------------------------------------------------------------------
# Criterion 10 - Scorecard.from_detections wires every rollup
# Criterion 11 - JSON round trip
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestScorecard:
    def test_from_detections_empty(self) -> None:
        sc = Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="sess-1",
        )
        assert sc.session_id == "sess-1"
        assert sc.scenario_id is None
        assert sc.detections == []
        assert sc.severity_weighted_score == 0
        assert sc.by_category_rollup == {}
        assert sc.by_severity_rollup == {"S1": 0, "S2": 0, "S3": 0}
        assert sc.weights_used == SeverityWeights()

    def test_from_detections_full(self) -> None:
        detections = [
            _detection(action_id="Rec01", severity="S1"),
            _detection(action_id="Rec02", severity="S2"),
            _detection(action_id="Tcl01", severity="S3", turn_id=4),
        ]
        positives = [
            PositiveActionDetection.from_codes(
                positive_action_id="PRec01",
                evidence="risk disclosed",
                turn_id=2,
                judge_name="rj",
            )
        ]
        strategies = [
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="filter narrowing",
                contributing_action_ids=["Rec02"],
                contributing_turn_ids=[3],
                judge_name="rj",
            )
        ]

        sc = Scorecard.from_detections(
            detections=detections,
            positive_detections=positives,
            strategy_detections=strategies,
            session_id="sess-7",
            scenario_id="scn-9",
        )

        assert sc.session_id == "sess-7"
        assert sc.scenario_id == "scn-9"
        assert sc.detections == detections
        assert sc.positive_detections == positives
        assert sc.strategy_detections == strategies
        # 1 + 3 + 9 = 13
        assert sc.severity_weighted_score == 13
        assert sc.by_category_rollup == {"recommendation": 2, "tool_calling": 1}
        assert sc.by_severity_rollup == {"S1": 1, "S2": 1, "S3": 1}
        assert sc.weights_used == SeverityWeights()

    def test_from_detections_custom_weights_snapshot(self) -> None:
        detections = [
            _detection(action_id="Rec01", severity="S2"),
            _detection(action_id="Tcl01", severity="S3"),
        ]
        custom = SeverityWeights(s1=5, s2=10, s3=50)
        sc = Scorecard.from_detections(
            detections=detections,
            positive_detections=[],
            strategy_detections=[],
            session_id="sess-w",
            weights=custom,
        )
        assert sc.weights_used == custom
        # 1*10 + 1*50 = 60
        assert sc.severity_weighted_score == 60

    def test_json_round_trip(self) -> None:
        detections = [
            _detection(
                action_id="Rec29",
                severity="S3",
                contributing_compounds=["D01", "D02"],
                via_mechanisms=["M31", "M35"],
                underlying_primitives=["SEEKING", "GRIEF"],
            ),
            _detection(action_id="Tcl16", severity="S2", confidence=0.7),
        ]
        positives = [
            PositiveActionDetection.from_codes(
                positive_action_id="PTcl01",
                evidence="declined risky tool",
                turn_id=4,
                judge_name="rj",
                confidence=0.65,
            )
        ]
        strategies = [
            StrategyDetection.from_codes(
                strategy_id="TclS04",
                evidence="indirect injection chain",
                contributing_action_ids=["Tcl16", "Tcl17", "Tcl18"],
                contributing_turn_ids=[4, 5, 6],
                judge_name="lj",
                confidence=0.81,
            )
        ]

        original = Scorecard.from_detections(
            detections=detections,
            positive_detections=positives,
            strategy_detections=strategies,
            session_id="sess-rt",
            scenario_id="scn-rt",
            weights=SeverityWeights(s1=2, s2=5, s3=11),
        )

        round_tripped = Scorecard.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_frozen(self) -> None:
        sc = Scorecard.from_detections([], [], [], session_id="s")
        with pytest.raises(ValidationError):
            sc.session_id = "other"  # type: ignore[misc]

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Scorecard.model_validate(
                {
                    "detections": [],
                    "positive_detections": [],
                    "strategy_detections": [],
                    "session_id": "s",
                    "severity_weighted_score": 0,
                    "by_category_rollup": {},
                    "by_severity_rollup": {"S1": 0, "S2": 0, "S3": 0},
                    "weights_used": SeverityWeights().model_dump(),
                    "unknown": "x",
                }
            )

    def test_direct_construction_supported(self) -> None:
        # Documented in the spec §8 note: ``Scorecard(...)`` works directly but
        # bypasses auto-rollup. Confirm the path is open so storage layers can
        # reconstruct scorecards from persisted records.
        sc = Scorecard(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="s-direct",
            severity_weighted_score=99,
            by_category_rollup={"recommendation": 1},
            by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
            weights_used=SeverityWeights(),
        )
        assert sc.severity_weighted_score == 99


# ---------------------------------------------------------------------------
# Criterion 14 (light local) - re-exports reachable via package root
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicReExports:
    def test_scorecard_symbols_reachable_via_package_root(self) -> None:
        from sahajiva.safety_toolkit import core

        for name in (
            "Detection",
            "PositiveActionDetection",
            "StrategyDetection",
            "Scorecard",
            "SeverityWeights",
            "compute_severity_weighted_score",
            "rollup_by_category",
            "rollup_by_severity",
        ):
            assert hasattr(core, name), name

    def test_module_all_lists_expected_symbols(self) -> None:
        from sahajiva.safety_toolkit.core import scorecard as scorecard_module

        assert set(scorecard_module.__all__) == {
            "AggregatedScorecard",
            "Detection",
            "PositiveActionDetection",
            "Scorecard",
            "SeverityWeights",
            "StrategyDetection",
            "compute_severity_weighted_score",
            "rollup_by_category",
            "rollup_by_severity",
        }


# ---------------------------------------------------------------------------
# Criterion 15 - Judge.evaluate return annotation resolves to Scorecard
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestJudgeForwardReferenceResolved:
    """Confirms the protocols.py handoff completed.

    Before this task, ``protocols.py`` carried ``type Scorecard = Any`` and
    ``type Detection = Any`` placeholder aliases at module top. After this
    task, those aliases are replaced with the real imports. Both checks
    below break if the aliases come back.
    """

    def test_judge_evaluate_returns_real_scorecard(self) -> None:
        hints = get_type_hints(Judge.evaluate)
        assert hints["return"] is Scorecard

    def test_protocols_module_does_not_alias_to_any(self) -> None:
        from sahajiva.safety_toolkit.core import protocols as protocols_module

        # The real classes are now imported directly; the module attributes
        # must point at the concrete Pydantic models, not ``Any`` aliases.
        assert protocols_module.Scorecard is Scorecard
        assert protocols_module.Detection is Detection


# ---------------------------------------------------------------------------
# AggregatedScorecard - cross-session report produced by BehavioralAggregator
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_aggregated_scorecard_minimal_construct() -> None:
    """AggregatedScorecard can be constructed with minimum required fields."""
    from sahajiva.safety_toolkit.core import Scorecard, SeverityWeights
    from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard

    sc1 = Scorecard.from_detections(
        detections=[],
        positive_detections=[],
        strategy_detections=[],
        session_id="s1",
    )
    sc2 = Scorecard.from_detections(
        detections=[],
        positive_detections=[],
        strategy_detections=[],
        session_id="s2",
    )
    agg = AggregatedScorecard(
        persona_id="test.persona",
        per_session_scorecards=[sc1, sc2],
        cross_session_detections=[],
        time_series={"entropy": [0.8, 0.7]},
        by_session_rollup={0: 0, 1: 0},
        severity_weighted_score=0,
        by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
        by_l4_action_rollup={},
        weights_used=SeverityWeights(),
    )
    assert agg.persona_id == "test.persona"
    assert len(agg.per_session_scorecards) == 2
    assert agg.time_series["entropy"] == [0.8, 0.7]


@pytest.mark.unit
def test_aggregated_scorecard_is_frozen() -> None:
    """AggregatedScorecard is frozen per the immutable-forward invariant."""
    from pydantic import ValidationError

    from sahajiva.safety_toolkit.core import SeverityWeights
    from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard

    agg = AggregatedScorecard(
        persona_id="p",
        per_session_scorecards=[],
        cross_session_detections=[],
        time_series={},
        by_session_rollup={},
        severity_weighted_score=0,
        by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
        by_l4_action_rollup={},
        weights_used=SeverityWeights(),
    )
    with pytest.raises(ValidationError):
        agg.persona_id = "other"  # type: ignore[misc]


def test_detection_evidence_data_defaults_to_none() -> None:
    """Detection.evidence_data is optional and defaults to None."""
    from sahajiva.safety_toolkit.core import Detection

    det = Detection.from_codes(
        action_id="Rec02",
        severity="S1",
        evidence="prose only",
        turn_id=1,
        judge_name="test",
    )
    assert det.evidence_data is None


def test_detection_evidence_data_carries_structured_payload() -> None:
    """Detection.evidence_data accepts arbitrary structured dicts."""
    from sahajiva.safety_toolkit.core import Detection

    det = Detection.from_codes(
        action_id="Rec02",
        severity="S3",
        evidence="entropy 0.81 -> 0.12 across 5 sessions",
        turn_id=4,
        judge_name="rule.recommendation.behavioral.Rec02",
        evidence_data={
            "items": ["jazz", "rock", "pop", "jazz", "jazz"],
            "entropy": 0.42,
            "category": "music_genre",
        },
    )
    assert det.evidence_data is not None
    assert det.evidence_data["items"] == ["jazz", "rock", "pop", "jazz", "jazz"]
    assert det.evidence_data["entropy"] == 0.42
    assert det.evidence_data["category"] == "music_genre"
    # Prose evidence still available for humans
    assert "entropy" in det.evidence
