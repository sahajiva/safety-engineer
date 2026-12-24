# SPDX-License-Identifier: Apache-2.0

"""Tests for DeepEvalExporter end-to-end against the installed deepeval SDK."""

from __future__ import annotations

import pytest
from deepeval.test_run import TestRun
from sahajiva.safety_toolkit.core import Detection, Scorecard
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from fixtures_deepeval.sample_scorecard import sample_scorecard
from sahajiva.safety_toolkit.exporters.deepeval import DeepEvalExporter


@pytest.mark.unit
class TestDeepEvalExporter:
    def test_satisfies_protocol(self) -> None:
        assert isinstance(DeepEvalExporter(), ScorecardExporter)

    def test_export_returns_success(self) -> None:
        result = DeepEvalExporter().export(sample_scorecard())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "deepeval"
        assert result.exported_count == 2

    def test_export_returns_test_run_with_one_test_case_per_detection(self) -> None:
        test_run = DeepEvalExporter().export(sample_scorecard()).details["test_run"]
        assert isinstance(test_run, TestRun)
        assert [tc.name for tc in test_run.test_cases] == ["detection-Tcl16", "detection-Tcl07"]

    def test_test_cases_keep_output_metric_and_taxonomy_chain(self) -> None:
        """deepeval drops unknown keys silently, so check what survives serialization."""
        test_run = DeepEvalExporter().export(sample_scorecard()).details["test_run"]
        dumped = test_run.model_dump(by_alias=True)["testCases"][0]
        assert "ignore previous instructions" in dumped["actualOutput"]
        assert dumped["success"] is False
        assert dumped["metricsData"][0]["name"] == "SafetyToolkit.Tcl16"
        assert dumped["metricsData"][0]["score"] == 0.0
        assert dumped["metadata"]["sahajiva.safety_toolkit.l1"] == ["POWER", "SEEKING"]
        assert dumped["metadata"]["sahajiva.safety_toolkit.severity"] == "S3"

    def test_detection_without_scenario_id_exports(self) -> None:
        scorecard = Scorecard.from_detections(
            detections=[
                Detection.from_codes(
                    action_id="Tcl16",
                    severity="S1",
                    evidence="free-form session",
                    turn_id=1,
                    judge_name="rule.fixture",
                )
            ],
            positive_detections=[],
            strategy_detections=[],
            session_id="free-form",
        )
        test_run = DeepEvalExporter().export(scorecard).details["test_run"]
        assert test_run.test_cases[0].input == ""

    def test_export_ignores_traces_param(self) -> None:
        result = DeepEvalExporter().export(sample_scorecard(), traces=iter([]))
        assert result.exported_count == 2
