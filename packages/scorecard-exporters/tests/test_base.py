# SPDX-License-Identifier: Apache-2.0
"""Tests for the ScorecardExporter Protocol + ExportResult model."""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from sahajiva.safety_toolkit.core import Scorecard, TraceEvent

from fixtures_scorecard_exporters.sample_scorecard import sample_scorecard
from sahajiva.safety_toolkit.scorecard_exporters.base import (
    ExportResult,
    ScorecardExporter,
)


class _FakeExporter:
    """Trivial Protocol implementer used to verify structural typing."""

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        del scorecard, traces
        return ExportResult(success=True, vendor="fake", exported_count=0)


@pytest.mark.unit
class TestProtocol:
    def test_fake_exporter_satisfies_protocol(self) -> None:
        exporter: ScorecardExporter = _FakeExporter()
        assert isinstance(exporter, ScorecardExporter)


@pytest.mark.unit
class TestExportResult:
    def test_construct_minimal(self) -> None:
        result = ExportResult(success=True, vendor="langfuse", exported_count=5)
        assert result.success is True
        assert result.vendor == "langfuse"
        assert result.exported_count == 5
        assert result.errors == []
        assert result.details == {}

    def test_construct_with_errors_marks_failure(self) -> None:
        result = ExportResult(
            success=False,
            vendor="langfuse",
            exported_count=2,
            errors=[{"code": "E1102", "message": "timeout"}],
        )
        assert result.success is False
        assert len(result.errors) == 1

    def test_round_trip_through_json(self) -> None:
        result = ExportResult(
            success=True,
            vendor="phoenix",
            exported_count=3,
            details={"run_id": "abc-123"},
        )
        round_tripped = ExportResult.model_validate_json(result.model_dump_json())
        assert round_tripped == result

    def test_exporter_call_returns_export_result(self) -> None:
        exporter = _FakeExporter()
        result = exporter.export(sample_scorecard())
        assert isinstance(result, ExportResult)
