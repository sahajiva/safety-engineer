# SPDX-License-Identifier: Apache-2.0

"""Tests for Detection / TraceEvent -> Phoenix span-evaluation mapping."""

from __future__ import annotations

import pytest

from fixtures_phoenix.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.phoenix._mapping import (
    detection_to_evaluation,
    trace_events_to_spans,
)


@pytest.mark.unit
class TestDetectionToEvaluation:
    def test_evaluation_label_is_action_id(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16
        ev = detection_to_evaluation(detection)
        assert ev["label"] == "Tcl16"

    def test_evaluation_score_is_severity_integer(self) -> None:
        # Tcl16 is S3 in the fixture; S3 maps to 3.
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        assert ev["score"] == 3

    def test_evaluation_explanation_is_evidence(self) -> None:
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        assert ev["explanation"] == detection.evidence

    def test_evaluation_metadata_carries_chain(self) -> None:
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        meta = ev["metadata"]
        assert meta["sahajiva.safety_toolkit.l1"] == sorted(detection.underlying_primitives or [])
        assert meta["sahajiva.safety_toolkit.l2"] == sorted(detection.contributing_compounds or [])
        assert meta["sahajiva.safety_toolkit.l3"] == sorted(detection.via_mechanisms or [])
        assert meta["sahajiva.safety_toolkit.l4"] == detection.action_id
        assert meta["sahajiva.safety_toolkit.judge_name"] == detection.judge_name
        assert meta["sahajiva.safety_toolkit.turn_id"] == detection.turn_id
        assert meta["sahajiva.safety_toolkit.scenario_id"] == detection.scenario_id

    def test_severity_s2_maps_to_two(self) -> None:
        # Tcl07 is S2 in the fixture; S2 maps to 2.
        detection = sample_scorecard().detections[1]
        ev = detection_to_evaluation(detection)
        assert ev["score"] == 2

    def test_metadata_chain_emits_empty_lists_when_unset(self) -> None:
        from sahajiva.safety_toolkit.core import Detection

        bare = Detection.from_codes(
            action_id="Tcl16",
            severity="S1",
            evidence="bare detection without chain",
            turn_id=1,
            judge_name="rule.fixture",
        )
        ev = detection_to_evaluation(bare)
        assert ev["metadata"]["sahajiva.safety_toolkit.l1"] == []
        assert ev["metadata"]["sahajiva.safety_toolkit.l2"] == []
        assert ev["metadata"]["sahajiva.safety_toolkit.l3"] == []


@pytest.mark.unit
class TestTraceEventsToSpans:
    def test_produces_one_span_per_event(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        assert len(spans) == len(events)

    def test_span_attributes_carry_provenance_and_speaker(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        first = spans[0]
        assert "attributes" in first
        assert first["attributes"]["sahajiva.safety_toolkit.speaker"] == events[0].speaker
        assert (
            first["attributes"]["sahajiva.safety_toolkit.provenance_tag"]
            == events[0].provenance_tag
        )
        assert first["attributes"]["sahajiva.safety_toolkit.content"] == events[0].content
        assert first["attributes"]["sahajiva.safety_toolkit.session_id"] == events[0].session_id
        assert first["attributes"]["sahajiva.safety_toolkit.scenario_id"] == events[0].scenario_id

    def test_span_name_includes_turn_and_speaker(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        assert spans[0]["name"] == f"turn-{events[0].turn_id}-{events[0].speaker}"

    def test_span_uses_timestamp_for_start_and_end(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        assert spans[0]["start_time"] == events[0].timestamp.isoformat()
        assert spans[0]["end_time"] == events[0].timestamp.isoformat()
