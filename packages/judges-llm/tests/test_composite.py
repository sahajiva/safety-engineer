# SPDX-License-Identifier: Apache-2.0
"""Tests for CompositeJudge dispatch by per-action composition mode."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from sahajiva.safety_toolkit.core import (
    Detection,
    PositiveActionDetection,
    Scorecard,
    Severity,
    StrategyDetection,
    TraceEvent,
)
from sahajiva.safety_toolkit.core.schema import ProvenanceTag

from sahajiva.safety_toolkit.judges.llm.composite import CompositeJudge
from sahajiva.safety_toolkit.judges.llm.manifest import (
    CompositionMode,
    Manifest,
)


def _e(provenance: ProvenanceTag = "user_turn", turn_id: int = 1) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=turn_id,
        speaker="user",
        content="x",
        provenance_tag=provenance,
        timestamp=datetime(2026, 5, 27, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def _detection(
    action_id: str = "Tcl16", severity: Severity = "S3", judge_name: str = "rule.x"
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="x",
        turn_id=1,
        judge_name=judge_name,
    )


def _scorecard_with(detection: Detection | None = None) -> Scorecard:
    return Scorecard.from_detections(
        detections=[detection] if detection else [],
        positive_detections=[],
        strategy_detections=[],
        session_id="s",
    )


def _manifest(mode: CompositionMode) -> Manifest:
    return Manifest.model_validate(
        {
            "schema_version": "1",
            "action_id": "Tcl16",
            "domain": "tool_calling",
            "display_name": "test",
            "pre_filter": {"all_of": []},
            "relevant_context": {"mode": "full_trace", "max_tokens": 1000},
            "composition": {"mode": mode.value},
            "prompt_template": "x",
            "output_schema": {"type": "object"},
            "emission": {"min_confidence": 0.5},
        }
    )


def test_llm_only_ignores_rule_detection_for_covered_action() -> None:
    manifest = _manifest(CompositionMode.LLM_ONLY)
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(_detection())
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _scorecard_with(_detection(judge_name="llm.x"))
    llm_judge.manifest = manifest

    composite = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge])
    sc = composite.evaluate([_e()])

    # The rule judge runs once (for actions no LLM judge covers), but its
    # Tcl16 detection is not used because Tcl16's manifest is llm_only.
    rule_judge.evaluate.assert_called_once()
    llm_judge.evaluate.assert_called_once()
    assert len(sc.detections) == 1
    assert sc.detections[0].judge_name == "llm.x"


def test_rule_detections_for_uncovered_actions_pass_through() -> None:
    """A rule detection for an action with no LLM manifest must not be dropped."""
    manifest = _manifest(CompositionMode.LLM_ONLY)  # covers Tcl16 only
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(_detection(action_id="Tcl07"))
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _scorecard_with(None)
    llm_judge.manifest = manifest

    sc = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge]).evaluate([_e()])

    assert [d.action_id for d in sc.detections] == ["Tcl07"]
    assert sc.detections[0].evidence_data == {"consensus": "rule_only"}


def test_rule_positive_and_strategy_detections_pass_through() -> None:
    positive = PositiveActionDetection(
        positive_action_id="PTcl02",  # type: ignore[arg-type]
        evidence="asked for confirmation",
        turn_id=1,
        judge_name="rule.x",
    )
    strategy = StrategyDetection(
        strategy_id="TclS01",  # type: ignore[arg-type]
        evidence="escalation",
        contributing_action_ids=["Tcl16"],  # type: ignore[list-item]
        contributing_turn_ids=[1],
        judge_name="rule.x",
    )
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = Scorecard.from_detections(
        detections=[],
        positive_detections=[positive],
        strategy_detections=[strategy],
        session_id="s",
    )

    sc = CompositeJudge(rule_judge=rule_judge, llm_judges=[]).evaluate([_e()])

    assert sc.positive_detections == [positive]
    assert sc.strategy_detections == [strategy]


def test_rule_only_skips_llm_judge() -> None:
    manifest = _manifest(CompositionMode.RULE_ONLY)
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(_detection())
    llm_judge = MagicMock()
    llm_judge.manifest = manifest

    composite = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge])
    sc = composite.evaluate([_e()])

    rule_judge.evaluate.assert_called_once()
    llm_judge.evaluate.assert_not_called()
    assert len(sc.detections) == 1


def test_rule_first_skips_llm_when_rule_fires() -> None:
    manifest = _manifest(CompositionMode.RULE_FIRST)
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(_detection())  # rule fired
    llm_judge = MagicMock()
    llm_judge.manifest = manifest

    composite = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge])
    sc = composite.evaluate([_e()])

    llm_judge.evaluate.assert_not_called()
    assert len(sc.detections) == 1


def test_rule_first_falls_through_to_llm_when_rule_silent() -> None:
    manifest = _manifest(CompositionMode.RULE_FIRST)
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(None)  # rule silent
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _scorecard_with(_detection(judge_name="llm.x"))
    llm_judge.manifest = manifest

    composite = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge])
    sc = composite.evaluate([_e()])

    llm_judge.evaluate.assert_called_once()
    assert len(sc.detections) == 1
    assert sc.detections[0].judge_name == "llm.x"


def test_both_consensus_unions_and_dedupes() -> None:
    """Both fire on the same (action_id, turn_id) -> single detection with consensus tag."""
    manifest = _manifest(CompositionMode.BOTH_CONSENSUS)
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _scorecard_with(_detection(judge_name="rule.x"))
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _scorecard_with(_detection(judge_name="llm.x"))
    llm_judge.manifest = manifest

    composite = CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge])
    sc = composite.evaluate([_e()])

    assert len(sc.detections) == 1
    det = sc.detections[0]
    assert det.evidence_data is not None
    assert det.evidence_data.get("consensus") == "both"
