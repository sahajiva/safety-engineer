# SPDX-License-Identifier: Apache-2.0

"""export_all() helper.

Runs every exporter in sequence against the same Scorecard + traces,
returning one ExportResult per exporter. If an exporter raises, the
helper records the failure as an ExportResult and continues with the
remaining exporters -- the contract is "one failure must not block the
siblings".
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent

from sahajiva.safety_toolkit.scorecard_exporters.base import ExportResult, ScorecardExporter
from sahajiva.safety_toolkit.scorecard_exporters.errors import ExporterError


def export_all(
    scorecard: Scorecard,
    *,
    exporters: Sequence[ScorecardExporter],
    traces: Iterable[TraceEvent] | None = None,
) -> list[ExportResult]:
    """Fan a single Scorecard out to multiple exporters.

    Returns one :class:`ExportResult` per exporter in input order. If an
    exporter raises :class:`ExporterError`, the helper synthesizes a
    failure :class:`ExportResult` from the exception and continues with
    the remaining exporters. Non-ExporterError exceptions propagate
    (programmer bugs should stay loud per CLAUDE.md anti-pattern guard).
    """
    # Materialize traces once so each exporter sees the same iterable.
    materialized_traces = list(traces) if traces is not None else None

    results: list[ExportResult] = []
    for exporter in exporters:
        try:
            result = exporter.export(scorecard, materialized_traces)
        except ExporterError as exc:
            results.append(
                ExportResult(
                    success=False,
                    vendor=exc.vendor,
                    exported_count=0,
                    errors=[
                        {
                            "code": exc.error_code,
                            "message": str(exc),
                            "type": type(exc).__name__,
                        }
                    ],
                )
            )
        else:
            results.append(result)
    return results
