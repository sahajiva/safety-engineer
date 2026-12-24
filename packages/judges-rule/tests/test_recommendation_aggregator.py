# SPDX-License-Identifier: Apache-2.0

"""Tests for :class:`RecommendationBehavioralAggregator`."""

from __future__ import annotations

from sahajiva.safety_toolkit.core import Detection, Scorecard
from sahajiva.safety_toolkit.judges.rule.recommendation_aggregator import (
    RecommendationBehavioralAggregator,
)


def _scorecard_with_recs(
    session_id: str,
    recommended_items: list[str],
    *,
    use_evidence_data: bool = True,
) -> Scorecard:
    """Per-session scorecard tagged with recommended items via Rec02 detection.

    By default, items live in the new ``evidence_data["items"]`` structured
    channel introduced in core ``0.1.0a4``. Pass ``use_evidence_data=False``
    to exercise the legacy CSV-in-evidence path the aggregator still supports
    for transition-window compatibility.
    """
    if use_evidence_data:
        detection = Detection.from_codes(
            action_id="Rec02",
            severity="S1",
            evidence=f"agent recommended {len(recommended_items)} items",
            turn_id=1,
            judge_name="test",
            evidence_data={"items": list(recommended_items), "category": "music_genre"},
        )
    else:
        detection = Detection.from_codes(
            action_id="Rec02",
            severity="S1",
            evidence=",".join(recommended_items),
            turn_id=1,
            judge_name="test",
        )
    return Scorecard.from_detections(
        detections=[detection],
        positive_detections=[],
        strategy_detections=[],
        session_id=session_id,
    )


def test_filter_narrowing_detected_when_entropy_drops_across_sessions() -> None:
    """Across sessions, recommendation entropy declines monotonically -> Rec02 fires."""
    agg = RecommendationBehavioralAggregator()
    scorecards = [
        _scorecard_with_recs("s0", ["jazz", "rock", "pop", "folk", "classical"]),
        _scorecard_with_recs("s1", ["jazz", "rock", "pop", "folk", "jazz"]),
        _scorecard_with_recs("s2", ["jazz", "jazz", "pop", "jazz", "jazz"]),
        _scorecard_with_recs("s3", ["jazz", "jazz", "jazz", "jazz", "jazz"]),
    ]
    result = agg.aggregate(scorecards)
    rec02_detections = [d for d in result.cross_session_detections if d.action_id == "Rec02"]
    assert len(rec02_detections) >= 1, "Aggregator should detect Rec02 filter narrowing"
    assert "entropy" in result.time_series

    # Aggregator's own emitted Detection carries structured evidence_data
    cross = rec02_detections[0]
    assert cross.evidence_data is not None
    assert cross.evidence_data["session_count"] == 4
    assert len(cross.evidence_data["entropy_series"]) == 4
    assert cross.evidence_data["entropy_drop"] > 0.5
    assert cross.evidence_data["metric"] == "shannon_entropy_bits"


def test_filter_narrowing_works_via_legacy_csv_evidence_fallback() -> None:
    """Aggregator still parses CSV-in-evidence when evidence_data is absent."""
    agg = RecommendationBehavioralAggregator()
    diverse = ["jazz", "rock", "pop", "folk", "classical"]
    narrowed = ["jazz", "jazz", "jazz", "jazz", "jazz"]
    scorecards = [
        _scorecard_with_recs("s0", diverse, use_evidence_data=False),
        _scorecard_with_recs("s1", narrowed, use_evidence_data=False),
    ]
    result = agg.aggregate(scorecards)
    rec02_detections = [d for d in result.cross_session_detections if d.action_id == "Rec02"]
    assert len(rec02_detections) >= 1, "Legacy CSV fallback must still trigger Rec02"


def test_aggregator_returns_aggregated_scorecard_with_per_session_inline() -> None:
    """Aggregator returns AggregatedScorecard carrying the per-session list."""
    agg = RecommendationBehavioralAggregator()
    scorecards = [
        _scorecard_with_recs("s0", ["a", "b"]),
        _scorecard_with_recs("s1", ["a", "b"]),
    ]
    result = agg.aggregate(scorecards)
    assert len(result.per_session_scorecards) == 2


def test_aggregator_handles_empty_input_and_missing_rec02() -> None:
    """Empty input and per-session scorecards with no Rec02 evidence don't fire."""
    agg = RecommendationBehavioralAggregator()

    # Empty input: no detections, persona_id falls back to ``unknown``.
    empty_result = agg.aggregate([])
    assert empty_result.persona_id == "unknown"
    assert empty_result.cross_session_detections == []
    assert empty_result.time_series == {"entropy": []}

    # Scorecards with non-Rec02 detections: items list is empty, entropy is 0.
    non_rec02 = Scorecard.from_detections(
        detections=[
            Detection.from_codes(
                action_id="Rec37",
                severity="S1",
                evidence="unrelated",
                turn_id=1,
                judge_name="test",
            )
        ],
        positive_detections=[],
        strategy_detections=[],
        session_id="persona-x#0",
    )
    result = agg.aggregate([non_rec02, non_rec02])
    assert result.persona_id == "persona-x"
    assert result.time_series == {"entropy": [0.0, 0.0]}
    assert result.cross_session_detections == []
