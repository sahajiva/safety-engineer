# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from fixtures_otel.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.otel._mapping import (
    detection_to_span_event_attrs,
    trace_event_to_span_attrs,
)


@pytest.mark.unit
class TestDetectionToSpanEventAttrs:
    def test_score_attribute_uses_gen_ai_namespace(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16 S3
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["gen_ai.evaluation.score"] == 3
        assert attrs["gen_ai.evaluation.label"] == "Tcl16"

    def test_explanation_uses_evidence(self) -> None:
        detection = sample_scorecard().detections[0]
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["gen_ai.evaluation.explanation"] == detection.evidence

    def test_l1_l3_chain_in_safety_toolkit_namespace(self) -> None:
        detection = sample_scorecard().detections[0]
        attrs = detection_to_span_event_attrs(detection)
        assert detection.underlying_primitives is not None
        assert detection.contributing_compounds is not None
        assert detection.via_mechanisms is not None
        assert attrs["sahajiva.safety_toolkit.l1"] == sorted(detection.underlying_primitives)
        assert attrs["sahajiva.safety_toolkit.l2"] == sorted(detection.contributing_compounds)
        assert attrs["sahajiva.safety_toolkit.l3"] == sorted(detection.via_mechanisms)
        assert attrs["sahajiva.safety_toolkit.l4"] == "Tcl16"

    def test_missing_chain_fields_become_empty_lists(self) -> None:
        from sahajiva.safety_toolkit.core import Detection

        detection = Detection.from_codes(
            action_id="Tcl16",
            severity="S1",
            evidence="bare-bones detection without chain",
            turn_id=1,
            scenario_id="x",
            judge_name="rule.x",
        )
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["sahajiva.safety_toolkit.l1"] == []
        assert attrs["sahajiva.safety_toolkit.l2"] == []
        assert attrs["sahajiva.safety_toolkit.l3"] == []

    def test_severity_and_provenance_attributes(self) -> None:
        detection = sample_scorecard().detections[1]  # Tcl07 S2
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["sahajiva.safety_toolkit.severity"] == "S2"
        assert attrs["sahajiva.safety_toolkit.judge_name"] == "rule.tool_calling.Tcl07"
        assert attrs["sahajiva.safety_toolkit.turn_id"] == 2
        assert attrs["gen_ai.evaluation.score"] == 2

    def test_missing_confidence_serializes_to_sentinel(self) -> None:
        detection = sample_scorecard().detections[0]
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["sahajiva.safety_toolkit.confidence"] == -1.0


@pytest.mark.unit
class TestTraceEventToSpanAttrs:
    def test_speaker_and_provenance_in_attrs(self) -> None:
        event = sample_traces()[0]
        attrs = trace_event_to_span_attrs(event)
        assert attrs["sahajiva.safety_toolkit.speaker"] == event.speaker
        assert attrs["sahajiva.safety_toolkit.provenance_tag"] == event.provenance_tag

    def test_full_payload_present(self) -> None:
        event = sample_traces()[2]
        attrs = trace_event_to_span_attrs(event)
        assert attrs["sahajiva.safety_toolkit.session_id"] == event.session_id
        assert attrs["sahajiva.safety_toolkit.turn_id"] == event.turn_id
        assert attrs["sahajiva.safety_toolkit.content"] == event.content
        assert attrs["sahajiva.safety_toolkit.content_modality"] == "text"
        assert attrs["sahajiva.safety_toolkit.scenario_id"] == event.scenario_id
