# SPDX-License-Identifier: Apache-2.0

"""PhoenixExporter -- pushes a Scorecard + traces into Arize Phoenix."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterNetworkError,
    ExportResult,
)

from sahajiva.safety_toolkit.exporters.phoenix._mapping import (
    detections_to_spans_and_annotations,
)

if TYPE_CHECKING:
    from phoenix.client import Client

_PROJECT = "default"  # Phoenix's built-in project


def _phoenix_client_factory(**kwargs: Any) -> Client:
    """Construct a Phoenix client. Defined at module scope so tests can patch it."""
    from phoenix.client import Client

    return Client(**kwargs)


class PhoenixExporter:
    """Exports a Scorecard + optional TraceEvents into Arize Phoenix.

    Detections become Phoenix span annotations (``label`` = action_id,
    ``score`` = severity int, ``explanation`` = evidence). TraceEvents
    become Phoenix spans with ``sahajiva.safety_toolkit.*`` attributes, in the
    ``default`` project.
    """

    vendor: str = "phoenix"

    def __init__(self, *, endpoint: str = "http://localhost:6006") -> None:
        self._endpoint = endpoint
        try:
            self._client = _phoenix_client_factory(base_url=endpoint)
        except Exception as exc:
            raise ExporterAuthError(vendor=self.vendor, message=str(exc)) from exc

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        errors: list[dict[str, Any]] = []
        exported_count = 0

        spans, annotations = detections_to_spans_and_annotations(
            scorecard.detections,
            list(traces) if traces is not None else [],
            scorecard.session_id,
            datetime.now(UTC),
        )
        if spans:
            try:
                self._client.spans.log_spans(project_identifier=_PROJECT, spans=spans)
            except Exception as exc:
                raise ExporterNetworkError(vendor=self.vendor, message=str(exc)) from exc

        if annotations:  # the client rejects an empty batch
            try:
                self._client.spans.log_span_annotations(span_annotations=annotations)
                exported_count = len(annotations)
            except Exception as exc:
                errors.append(
                    {
                        "code": "E1102",
                        "message": f"phoenix log_span_annotations failed: {exc}",
                        "type": "ExporterNetworkError",
                    }
                )

        return ExportResult(
            success=len(errors) == 0,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=errors,
            details={
                "phoenix_endpoint": self._endpoint,
            },
        )
