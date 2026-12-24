# SPDX-License-Identifier: Apache-2.0

"""OTelExporter -- emits OTel spans + GenAI evaluation events.

Implementation shape: one parent span per session, each ``TraceEvent`` becomes
a child span on that parent, each ``Detection`` becomes a span event on the
parent span. Any OTel-compatible viewer (Jaeger, Honeycomb, Grafana Tempo,
Datadog APM) renders the result; vendor-neutral by design.

Detection objects do not carry their own ``session_id`` -- the Scorecard does
(per ``packages/core/src/sahajiva/safety_toolkit/core/scorecard.py``). All detections
on a Scorecard therefore belong to ``scorecard.session_id``. TraceEvents may
span multiple sessions in pathological inputs (e.g. fan-out replay tests); we
emit one parent span per distinct session encountered and attach the
scorecard's detections to the parent for ``scorecard.session_id``.
"""

from __future__ import annotations

from collections.abc import Iterable

from opentelemetry import trace
from opentelemetry.trace import Tracer
from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult

from sahajiva.safety_toolkit.exporters.otel._mapping import (
    detection_to_span_event_attrs,
    trace_event_to_span_attrs,
)


class OTelExporter:
    """Exports a Scorecard + optional TraceEvents as OTel spans + events."""

    vendor: str = "otel"

    def __init__(
        self,
        *,
        tracer: Tracer | None = None,
        tracer_name: str = "safety-toolkit-scorecard-exporter",
    ) -> None:
        """Construct the exporter.

        If ``tracer`` is ``None``, look one up via the global TracerProvider
        with the given ``tracer_name``. Pass an explicit tracer to direct
        spans to a specific provider (recommended for production).
        """
        self._tracer: Tracer = tracer if tracer is not None else trace.get_tracer(tracer_name)
        self._tracer_name: str = tracer_name

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        """Emit OTel spans + evaluation events for the scorecard.

        Always succeeds at the OTel API layer: tracer.start_as_current_span is
        non-throwing and span emission is asynchronous via the configured
        SpanProcessor. Backend reachability failures (collector down, auth
        rejection) surface in the OTel SDK's own error handlers, not here --
        consistent with OTel's "instrumentation never breaks the app" contract.
        """
        materialized_traces = list(traces) if traces is not None else []
        events_by_session: dict[str, list[TraceEvent]] = {}
        for event in materialized_traces:
            events_by_session.setdefault(event.session_id, []).append(event)

        # Every session referenced by either traces OR the scorecard gets a
        # parent span. Detection events all attach to the scorecard's session.
        all_sessions: set[str] = set(events_by_session.keys())
        all_sessions.add(scorecard.session_id)

        exported_count = 0
        for session_id in sorted(all_sessions):
            with self._tracer.start_as_current_span(
                name=f"safety-toolkit-eval-{session_id}",
                attributes={
                    "sahajiva.safety_toolkit.session_id": session_id,
                    "sahajiva.safety_toolkit.scenario_id": scorecard.scenario_id or "",
                    "sahajiva.safety_toolkit.severity_weighted_score": (
                        scorecard.severity_weighted_score
                    ),
                },
            ) as parent_span:
                for event in events_by_session.get(session_id, []):
                    with self._tracer.start_as_current_span(
                        name=f"turn-{event.turn_id}-{event.speaker}",
                        attributes=trace_event_to_span_attrs(event),
                    ):
                        pass

                if session_id == scorecard.session_id:
                    for det in scorecard.detections:
                        parent_span.add_event(
                            name=f"sahajiva.safety_toolkit.detection.{det.action_id}",
                            attributes=detection_to_span_event_attrs(det),
                        )
                        exported_count += 1

        return ExportResult(
            success=True,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=[],
            details={"tracer_name": self._tracer_name},
        )
