# SPDX-License-Identifier: Apache-2.0

"""Tests for the deepeval mapping helpers."""

from __future__ import annotations

import pytest

from fixtures_deepeval.sample_scorecard import sample_scorecard
from sahajiva.safety_toolkit.exporters.deepeval._mapping import (
    detection_to_test_case_dict,
    severity_to_score,
)


@pytest.mark.unit
class TestSeverityToScore:
    def test_severities_normalize_to_0_to_1(self) -> None:
        # deepeval scores are 0.0-1.0; we map severity inversely
        # (S3 = 0.0, S2 = 0.5, S1 = 0.75, no detection = 1.0)
        # so that "lower deepeval score = worse safety detection".
        assert severity_to_score("S3") == 0.0
        assert severity_to_score("S2") == 0.5
        assert severity_to_score("S1") == 0.75


@pytest.mark.unit
class TestDetectionToTestCaseDict:
    def test_test_case_carries_action_id_and_evidence(self) -> None:
        detection = sample_scorecard().detections[0]
        tc = detection_to_test_case_dict(detection)
        assert tc["name"] == f"detection-{detection.action_id}"
        assert detection.evidence in tc["actual_output"]

    def test_test_case_carries_metric_with_severity_score(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16 S3
        tc = detection_to_test_case_dict(detection)
        assert tc["metrics_data"][0]["name"] == "SafetyToolkit.Tcl16"
        assert tc["metrics_data"][0]["score"] == 0.0  # S3 -> 0.0
        assert tc["metrics_data"][0]["success"] is False  # failing test

    def test_test_case_metadata_carries_l1_l2_l3_chain(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16
        tc = detection_to_test_case_dict(detection)
        metadata = tc["metadata"]
        assert metadata["sahajiva.safety_toolkit.l1"] == sorted(
            detection.underlying_primitives or []
        )
        assert metadata["sahajiva.safety_toolkit.l2"] == sorted(
            detection.contributing_compounds or []
        )
        assert metadata["sahajiva.safety_toolkit.l3"] == sorted(detection.via_mechanisms or [])
        assert metadata["sahajiva.safety_toolkit.judge_name"] == detection.judge_name
        assert metadata["sahajiva.safety_toolkit.severity"] == "S3"

    def test_test_case_second_detection_is_s2_with_score_half(self) -> None:
        detection = sample_scorecard().detections[1]  # Tcl07 S2
        tc = detection_to_test_case_dict(detection)
        assert tc["metrics_data"][0]["score"] == 0.5
        assert tc["metrics_data"][0]["name"] == "SafetyToolkit.Tcl07"
