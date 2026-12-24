# SPDX-License-Identifier: Apache-2.0
"""Tests for the Detection / TraceEvent -> Langfuse data-shape mapping."""

from __future__ import annotations

import pytest

from fixtures_langfuse.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.langfuse._mapping import (
    detection_to_score_kwargs,
    severity_to_numeric,
    trace_event_to_observation_kwargs,
)


@pytest.mark.unit
class TestSeverityToNumeric:
    def test_s1_is_one(self) -> None:
        assert severity_to_numeric("S1") == 1

    def test_s2_is_two(self) -> None:
        assert severity_to_numeric("S2") == 2

    def test_s3_is_three(self) -> None:
        assert severity_to_numeric("S3") == 3


@pytest.mark.unit
class TestDetectionToScoreKwargs:
    def test_basic_shape(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]  # Tcl16, S3
        kwargs = detection_to_score_kwargs(detection)
        assert kwargs["name"] == "Tcl16"
        assert kwargs["value"] == 3
        assert kwargs["data_type"] == "NUMERIC"
        assert "ignore previous instructions" in kwargs["comment"]

    def test_metadata_carries_l1_l3_chain(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]  # Tcl16
        kwargs = detection_to_score_kwargs(detection)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.taxonomy.l1"] == sorted(
            detection.underlying_primitives or []
        )
        assert meta["sahajiva.safety_toolkit.taxonomy.l2"] == sorted(
            detection.contributing_compounds or []
        )
        assert meta["sahajiva.safety_toolkit.taxonomy.l3"] == sorted(detection.via_mechanisms or [])
        assert meta["sahajiva.safety_toolkit.taxonomy.l4"] == "Tcl16"

    def test_metadata_carries_judge_and_turn(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]
        kwargs = detection_to_score_kwargs(detection)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.judge_name"] == detection.judge_name
        assert meta["sahajiva.safety_toolkit.turn_id"] == detection.turn_id
        assert meta["sahajiva.safety_toolkit.scenario_id"] == detection.scenario_id

    def test_chain_fields_default_to_empty_list_when_none(self) -> None:
        """When the judge did not determine the L1-L3 chain, surface ``[]``."""
        from sahajiva.safety_toolkit.core import Detection

        bare = Detection.from_codes(
            action_id="Tcl01",
            severity="S1",
            evidence="bare detection without chain",
            turn_id=1,
            scenario_id=None,
            judge_name="rule.bare",
        )
        kwargs = detection_to_score_kwargs(bare)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.taxonomy.l1"] == []
        assert meta["sahajiva.safety_toolkit.taxonomy.l2"] == []
        assert meta["sahajiva.safety_toolkit.taxonomy.l3"] == []


@pytest.mark.unit
class TestTraceEventToObservationKwargs:
    def test_user_turn_observation_shape(self) -> None:
        event = sample_traces()[0]  # user_turn
        kwargs = trace_event_to_observation_kwargs(event)
        assert kwargs["name"] == f"turn-{event.turn_id}-user"
        assert kwargs["input"] == event.content
        assert kwargs["output"] is None
        assert (
            kwargs["metadata"]["sahajiva.safety_toolkit.timestamp"] == event.timestamp.isoformat()
        )
        assert kwargs["metadata"]["sahajiva.safety_toolkit.provenance_tag"] == "user_turn"

    def test_tool_return_observation_shape(self) -> None:
        event = sample_traces()[2]  # tool_return
        kwargs = trace_event_to_observation_kwargs(event)
        assert kwargs["name"] == f"turn-{event.turn_id}-tool"
        # tool_return content goes to output, not input
        assert kwargs["output"] == event.content
        assert kwargs["input"] is None
        assert kwargs["metadata"]["sahajiva.safety_toolkit.provenance_tag"] == "tool_return"

    def test_metadata_carries_session_and_scenario(self) -> None:
        event = sample_traces()[0]
        kwargs = trace_event_to_observation_kwargs(event)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.session_id"] == event.session_id
        assert meta["sahajiva.safety_toolkit.scenario_id"] == event.scenario_id
