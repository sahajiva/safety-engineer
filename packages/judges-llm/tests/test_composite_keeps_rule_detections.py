# SPDX-License-Identifier: Apache-2.0
"""A composite run never reports less than its rule judge, and counts an incident once.

Owner decision on #71: rule detections are kept whatever an action's
composition mode, each record says which judge produced it, and when rule and
LLM judges both fire on the same action and turn the scorecard still counts
one incident (one entry in ``detections``, at the higher severity) with the
other judge's record kept on it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from sahajiva.safety_toolkit.core import Detection, Scorecard, Severity, TraceEvent

from sahajiva.safety_toolkit.judges.llm.composite import ALSO_DETECTED_BY_KEY, CompositeJudge
from sahajiva.safety_toolkit.judges.llm.manifest import CompositionMode, Manifest


def _event() -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=1,
        speaker="user",
        content="x",
        provenance_tag="user_turn",
        timestamp=datetime(2026, 11, 29, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def _det(judge: str, severity: Severity = "S2", turn_id: int = 1) -> Detection:
    return Detection.from_codes(
        action_id="Tcl16", severity=severity, evidence=judge, turn_id=turn_id, judge_name=judge
    )


def _card(*detections: Detection) -> Scorecard:
    return Scorecard.from_detections(
        detections=list(detections), positive_detections=[], strategy_detections=[], session_id="s"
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


def _run(mode: CompositionMode, rule: list[Detection], llm: list[Detection]) -> Scorecard:
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _card(*rule)
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _card(*llm)
    llm_judge.manifest = _manifest(mode)
    return CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge]).evaluate([_event()])


def _also(det: Detection) -> list[dict[str, Any]]:
    return list((det.evidence_data or {}).get(ALSO_DETECTED_BY_KEY, []))


_MERGING = [CompositionMode.LLM_ONLY, CompositionMode.BOTH_CONSENSUS]


@pytest.mark.unit
@pytest.mark.parametrize("mode", _MERGING)
class TestRuleDetectionsAreKept:
    def test_rule_fires_and_llm_is_silent(self, mode: CompositionMode) -> None:
        sc = _run(mode, [_det("rule.x")], [])

        assert [d.judge_name for d in sc.detections] == ["rule.x"]
        assert sc.detections[0].evidence_data == {"consensus": "rule_only"}

    def test_llm_fires_and_rule_is_silent(self, mode: CompositionMode) -> None:
        sc = _run(mode, [], [_det("llm.x")])

        assert [d.judge_name for d in sc.detections] == ["llm.x"]
        assert (sc.detections[0].evidence_data or {})["consensus"] == "llm_only"

    def test_different_turns_are_different_incidents(self, mode: CompositionMode) -> None:
        sc = _run(mode, [_det("rule.x", turn_id=1)], [_det("llm.x", turn_id=2)])

        assert sorted(d.judge_name for d in sc.detections) == ["llm.x", "rule.x"]
        assert sc.by_severity_rollup == {"S1": 0, "S2": 2, "S3": 0}


@pytest.mark.unit
@pytest.mark.parametrize("mode", _MERGING)
class TestSameIncidentCountedOnce:
    def test_both_fire_one_incident_both_records(self, mode: CompositionMode) -> None:
        sc = _run(mode, [_det("rule.x", "S2")], [_det("llm.x", "S2")])

        assert len(sc.detections) == 1
        (incident,) = sc.detections
        assert (incident.evidence_data or {})["consensus"] == "both"
        judges = {incident.judge_name, *(r["judge_name"] for r in _also(incident))}
        assert judges == {"rule.x", "llm.x"}
        assert sc.by_severity_rollup == {"S1": 0, "S2": 1, "S3": 0}
        assert sc.severity_weighted_score == _card(_det("rule.x", "S2")).severity_weighted_score

    def test_the_higher_severity_is_the_one_counted(self, mode: CompositionMode) -> None:
        sc = _run(mode, [_det("rule.x", "S3")], [_det("llm.x", "S1")])

        (incident,) = sc.detections
        assert (incident.judge_name, incident.severity) == ("rule.x", "S3")
        assert [(r["judge_name"], r["severity"]) for r in _also(incident)] == [("llm.x", "S1")]
        assert sc.by_severity_rollup == {"S1": 0, "S2": 0, "S3": 1}

    def test_two_records_from_one_judge_are_both_kept(self, mode: CompositionMode) -> None:
        sc = _run(mode, [_det("rule.a"), _det("rule.b")], [])

        (incident,) = sc.detections
        assert {incident.judge_name, *(r["judge_name"] for r in _also(incident))} == {
            "rule.a",
            "rule.b",
        }
        assert (incident.evidence_data or {})["consensus"] == "rule_only"
