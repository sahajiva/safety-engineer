# SPDX-License-Identifier: Apache-2.0

"""Tests for PhoenixExporter -- ScorecardExporter Protocol compliance + round-trip."""

from __future__ import annotations

from unittest.mock import MagicMock, create_autospec

import pytest
from phoenix.client import Client
from phoenix.client.resources.spans import Spans
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterNetworkError,
    ExportResult,
    ScorecardExporter,
)

from fixtures_phoenix.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.phoenix import PhoenixExporter


@pytest.fixture
def mock_phoenix_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    # Autospec so calls the installed Phoenix client does not support fail.
    mock_client = create_autospec(Client, instance=True)
    mock_client.spans = create_autospec(Spans, instance=True)

    def _factory(**_kwargs: object) -> MagicMock:
        return mock_client

    monkeypatch.setattr(
        "sahajiva.safety_toolkit.exporters.phoenix.exporter._phoenix_client_factory",
        _factory,
    )
    return mock_client


@pytest.mark.unit
class TestPhoenixExporter:
    def test_satisfies_protocol(self, mock_phoenix_client: MagicMock) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success(self, mock_phoenix_client: MagicMock) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "phoenix"
        assert result.exported_count == 2
        assert result.details["phoenix_endpoint"] == "http://localhost:6006"

    def test_each_detection_annotates_the_span_of_its_turn(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        exporter.export(sample_scorecard(), traces=sample_traces())
        mock_phoenix_client.spans.log_span_annotations.assert_called_once()
        annotations = mock_phoenix_client.spans.log_span_annotations.call_args.kwargs[
            "span_annotations"
        ]
        spans = mock_phoenix_client.spans.log_spans.call_args.kwargs["spans"]
        span_ids = {span["name"]: span["context"]["span_id"] for span in spans}
        assert [a["result"]["label"] for a in annotations] == ["Tcl16", "Tcl07"]
        assert annotations[0]["span_id"] == span_ids["turn-4-agent"]
        assert annotations[1]["span_id"] == span_ids["turn-2-agent"]
        assert annotations[0]["result"]["score"] == 3
        assert annotations[0]["annotator_kind"] == "CODE"

    def test_export_logs_spans_for_each_trace_event(self, mock_phoenix_client: MagicMock) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        exporter.export(sample_scorecard(), traces=sample_traces())
        mock_phoenix_client.spans.log_spans.assert_called_once()
        call_kwargs = mock_phoenix_client.spans.log_spans.call_args.kwargs
        assert call_kwargs["project_identifier"] == "default"
        assert len(call_kwargs["spans"]) == 4
        assert len({span["context"]["trace_id"] for span in call_kwargs["spans"]}) == 1

    def test_export_without_traces_creates_spans_to_annotate(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        result = exporter.export(sample_scorecard())
        assert result.success is True
        assert result.exported_count == 2
        spans = mock_phoenix_client.spans.log_spans.call_args.kwargs["spans"]
        assert [span["name"] for span in spans] == ["turn-4-detection", "turn-2-detection"]

    def test_export_without_detections_logs_no_annotations(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        empty = Scorecard.from_detections(
            detections=[],
            positive_detections=[],
            strategy_detections=[],
            session_id="empty-session",
        )
        result = PhoenixExporter().export(empty)
        assert result.success is True
        assert result.exported_count == 0
        mock_phoenix_client.spans.log_spans.assert_not_called()
        mock_phoenix_client.spans.log_span_annotations.assert_not_called()

    def test_client_construction_failure_raises_auth_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(**_kwargs: object) -> object:
            raise RuntimeError("invalid credentials")

        monkeypatch.setattr(
            "sahajiva.safety_toolkit.exporters.phoenix.exporter._phoenix_client_factory",
            _boom,
        )
        with pytest.raises(ExporterAuthError) as excinfo:
            PhoenixExporter(endpoint="http://localhost:6006")
        assert excinfo.value.vendor == "phoenix"

    def test_log_spans_failure_raises_network_error(self, mock_phoenix_client: MagicMock) -> None:
        mock_phoenix_client.spans.log_spans.side_effect = ConnectionError("phoenix unreachable")
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        with pytest.raises(ExporterNetworkError) as excinfo:
            exporter.export(sample_scorecard(), traces=sample_traces())
        assert excinfo.value.vendor == "phoenix"

    def test_log_evaluations_failure_records_partial_error(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        mock_phoenix_client.spans.log_span_annotations.side_effect = ConnectionError("timeout")
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        result = exporter.export(sample_scorecard())
        assert result.success is False
        assert result.exported_count == 0
        assert len(result.errors) == 1
        assert result.errors[0]["code"] == "E1102"
        assert result.errors[0]["type"] == "ExporterNetworkError"
