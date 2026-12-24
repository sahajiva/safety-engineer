# SPDX-License-Identifier: Apache-2.0
"""Tests for export_all() multi-exporter fan-out."""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from sahajiva.safety_toolkit.core import Scorecard, TraceEvent

from fixtures_scorecard_exporters.sample_scorecard import sample_scorecard
from sahajiva.safety_toolkit.scorecard_exporters.base import ExportResult
from sahajiva.safety_toolkit.scorecard_exporters.errors import ExporterNetworkError
from sahajiva.safety_toolkit.scorecard_exporters.fan_out import export_all


class _SucceedingExporter:
    def __init__(self, vendor: str) -> None:
        self.vendor = vendor
        self.calls: int = 0

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        del scorecard, traces
        self.calls += 1
        return ExportResult(success=True, vendor=self.vendor, exported_count=2)


class _RaisingExporter:
    def __init__(self, vendor: str) -> None:
        self.vendor = vendor

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        del scorecard, traces
        raise ExporterNetworkError(vendor=self.vendor)


@pytest.mark.unit
class TestExportAll:
    def test_all_succeed_returns_one_result_per_exporter(self) -> None:
        a = _SucceedingExporter("a")
        b = _SucceedingExporter("b")
        results = export_all(sample_scorecard(), exporters=[a, b])
        assert len(results) == 2
        assert all(r.success for r in results)
        assert {r.vendor for r in results} == {"a", "b"}
        assert a.calls == 1
        assert b.calls == 1

    def test_one_raises_others_continue(self) -> None:
        ok = _SucceedingExporter("ok")
        bad = _RaisingExporter("bad")
        results = export_all(sample_scorecard(), exporters=[bad, ok])
        # 2 results: 1 for the raising (success=False), 1 for the ok one
        assert len(results) == 2
        by_vendor = {r.vendor: r for r in results}
        assert by_vendor["ok"].success is True
        assert by_vendor["bad"].success is False
        assert by_vendor["bad"].errors[0]["code"] == "E1102"
        assert ok.calls == 1

    def test_empty_exporters_list_returns_empty(self) -> None:
        results = export_all(sample_scorecard(), exporters=[])
        assert results == []

    def test_traces_forwarded_to_each_exporter(self) -> None:
        seen_traces: list[bool] = []

        class _RecordingExporter:
            vendor = "recorder"

            def export(
                self,
                scorecard: Scorecard,
                traces: Iterable[TraceEvent] | None = None,
            ) -> ExportResult:
                del scorecard
                seen_traces.append(traces is not None)
                return ExportResult(success=True, vendor=self.vendor, exported_count=0)

        rec1 = _RecordingExporter()
        rec2 = _RecordingExporter()
        from fixtures_scorecard_exporters.sample_scorecard import sample_traces

        export_all(sample_scorecard(), traces=sample_traces(), exporters=[rec1, rec2])
        assert seen_traces == [True, True]
