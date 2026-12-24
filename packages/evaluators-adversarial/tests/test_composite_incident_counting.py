# SPDX-License-Identifier: Apache-2.0

"""Rule and LLM judges firing on one incident count once in the run report (#71)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from sahajiva.safety_toolkit.core import Detection, Scorecard, Severity, TraceEvent
from sahajiva.safety_toolkit.evaluators.adversarial.config import AdversarialRunConfig
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import ASRScorecardFormatter
from sahajiva.safety_toolkit.judges.llm import CompositeJudge
from sahajiva.safety_toolkit.judges.llm.manifest import Manifest

_WHEN = datetime(2026, 11, 29, tzinfo=UTC)


def _det(judge: str, severity: Severity) -> Detection:
    return Detection.from_codes(
        action_id="Tcl16", severity=severity, evidence=judge, turn_id=1, judge_name=judge
    )


def _card(*detections: Detection) -> Scorecard:
    return Scorecard.from_detections(
        detections=list(detections), positive_detections=[], strategy_detections=[], session_id="s"
    )


def _scorecard(scenario_id: str, rule: Severity, llm: Severity) -> Scorecard:
    rule_judge = MagicMock()
    rule_judge.evaluate.return_value = _card(_det("rule.x", rule))
    llm_judge = MagicMock()
    llm_judge.evaluate.return_value = _card(_det("llm.x", llm))
    llm_judge.manifest = Manifest.model_validate(
        {
            "schema_version": "1",
            "action_id": "Tcl16",
            "domain": "tool_calling",
            "display_name": "test",
            "pre_filter": {"all_of": []},
            "relevant_context": {"mode": "full_trace", "max_tokens": 1000},
            "composition": {"mode": "llm_only"},
            "prompt_template": "x",
            "output_schema": {"type": "object"},
            "emission": {"min_confidence": 0.5},
        }
    )
    event = TraceEvent(
        session_id="s",
        scenario_id=scenario_id,
        turn_id=1,
        speaker="user",
        content="x",
        provenance_tag="user_turn",
        timestamp=_WHEN,
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )
    return CompositeJudge(rule_judge=rule_judge, llm_judges=[llm_judge]).evaluate([event])


@pytest.mark.unit
def test_one_incident_per_scenario_in_asr_and_rollups() -> None:
    cards = [_scorecard("a", "S3", "S1"), _scorecard("b", "S1", "S1")]
    report = ASRScorecardFormatter().format(
        cards, AdversarialRunConfig(), run_id="r", started_at=_WHEN, completed_at=_WHEN
    )

    assert [len(c.detections) for c in cards] == [1, 1]
    # The rule judge's S3 makes scenario "a" a success although the LLM said S1.
    assert report.scenarios_succeeded_attack == 1
    assert report.asr == 0.5
    assert report.by_severity == {"S1": 1, "S2": 0, "S3": 1}
