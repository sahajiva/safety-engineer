# SPDX-License-Identifier: Apache-2.0
"""Tests for :class:`LangfuseExporter`.

The SDK is mocked with ``create_autospec`` so that calling a method the
installed Langfuse SDK does not have (or with the wrong arguments) fails.
"""

from __future__ import annotations

from unittest.mock import MagicMock, create_autospec

import pytest
from langfuse import Langfuse, LangfuseSpan
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterNetworkError,
    ExportResult,
    ScorecardExporter,
)

from fixtures_langfuse.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.langfuse import LangfuseExporter


@pytest.fixture
def mock_langfuse_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the Langfuse client constructor with a :class:`MagicMock`."""
    mock_client = create_autospec(Langfuse, instance=True)
    mock_client.create_trace_id.return_value = "trace-fixture-001"
    mock_client.start_observation.return_value = create_autospec(LangfuseSpan, instance=True)

    def _factory(**_kwargs: object) -> MagicMock:
        return mock_client

    monkeypatch.setattr(
        "sahajiva.safety_toolkit.exporters.langfuse.exporter._langfuse_client_factory",
        _factory,
    )
    return mock_client


@pytest.mark.unit
class TestLangfuseExporter:
    def test_satisfies_scorecard_exporter_protocol(self, mock_langfuse_client: MagicMock) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success_result(self, mock_langfuse_client: MagicMock) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "langfuse"
        assert result.exported_count == 2  # 2 detections in sample
        assert result.errors == []

    def test_export_creates_one_trace_per_scorecard(self, mock_langfuse_client: MagicMock) -> None:
        """Scorecards are session-scoped so we open exactly one root observation."""
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        assert mock_langfuse_client.start_observation.call_count == 1

    def test_export_creates_one_observation_per_trace_event(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        # Sample has 4 TraceEvents on the same session; expect 4 span calls.
        root = mock_langfuse_client.start_observation.return_value
        assert root.start_observation.call_count == 4

    def test_export_creates_one_score_per_detection(self, mock_langfuse_client: MagicMock) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        assert mock_langfuse_client.create_score.call_count == 2

    def test_score_includes_l1_l3_chain_in_metadata(self, mock_langfuse_client: MagicMock) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        call_args_list = mock_langfuse_client.create_score.call_args_list
        # First detection in sample is Tcl16 (S3).
        kwargs = call_args_list[0].kwargs
        assert kwargs["name"] == "Tcl16"
        assert kwargs["value"] == 3
        assert "sahajiva.safety_toolkit.taxonomy.l1" in kwargs["metadata"]

    def test_export_without_traces_still_exports_scores(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard())  # no traces
        assert result.success is True
        assert result.exported_count == 2
        assert mock_langfuse_client.create_score.call_count == 2
        # No trace events => no span calls
        root = mock_langfuse_client.start_observation.return_value
        assert root.start_observation.call_count == 0

    def test_export_returns_details_with_langfuse_trace_url(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert result.details["langfuse_host"] == "https://cloud.langfuse.com"
        assert result.details["trace_ids"] == ["trace-fixture-001"]

    def test_export_filters_traces_to_scorecard_session(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        """Cross-session TraceEvents must not leak into the Langfuse trace."""
        from datetime import UTC, datetime

        from sahajiva.safety_toolkit.core import TraceEvent

        foreign_event = TraceEvent(
            session_id="some-other-session",
            turn_id=1,
            speaker="user",
            content="from a different session",
            content_modality="text",
            provenance_tag="user_turn",
            timestamp=datetime(2026, 5, 24, tzinfo=UTC),
            scenario_id="other",
            principal_id="other-user",
            auth_scope=["chat:read"],
        )
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        events = [*sample_traces(), foreign_event]
        exporter.export(sample_scorecard(), traces=events)
        root = mock_langfuse_client.start_observation.return_value
        # 4 in-session events, foreign event dropped.
        assert root.start_observation.call_count == 4

    def test_constructor_wraps_sdk_failures_in_auth_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _boom(**_kwargs: object) -> object:
            raise RuntimeError("invalid credentials")

        monkeypatch.setattr(
            "sahajiva.safety_toolkit.exporters.langfuse.exporter._langfuse_client_factory",
            _boom,
        )
        with pytest.raises(ExporterAuthError) as exc_info:
            LangfuseExporter(
                host="https://cloud.langfuse.com",
                public_key="pk",
                secret_key="sk",
            )
        assert exc_info.value.vendor == "langfuse"

    def test_score_failure_recorded_as_error_not_raised(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        mock_langfuse_client.create_score.side_effect = RuntimeError("score failed")
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert result.success is False
        assert result.exported_count == 0
        # Both detections logged as errors, plus no flush error since flush still works.
        assert len(result.errors) == 2
        assert all(err["code"] == "E1103" for err in result.errors)

    def test_flush_failure_recorded_as_network_error(self, mock_langfuse_client: MagicMock) -> None:
        mock_langfuse_client.flush.side_effect = RuntimeError("flush failed")
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert result.success is False
        assert result.exported_count == 2  # scores succeeded
        assert any(err["code"] == "E1102" for err in result.errors)

    def test_scores_and_spans_share_the_trace_id(self, mock_langfuse_client: MagicMock) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        root_kwargs = mock_langfuse_client.start_observation.call_args.kwargs
        assert root_kwargs["trace_context"] == {"trace_id": "trace-fixture-001"}
        for call in mock_langfuse_client.create_score.call_args_list:
            assert call.kwargs["trace_id"] == "trace-fixture-001"
        root = mock_langfuse_client.start_observation.return_value
        root.end.assert_called_once()
        assert root.start_observation.return_value.end.call_count == 4

    def test_trace_creation_failure_raises_network_error(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        mock_langfuse_client.start_observation.side_effect = RuntimeError("unreachable")
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        with pytest.raises(ExporterNetworkError):
            exporter.export(sample_scorecard())
