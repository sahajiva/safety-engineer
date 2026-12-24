# SPDX-License-Identifier: Apache-2.0

"""LangfuseExporter -- pushes a Scorecard + traces into Langfuse.

Implementation notes:

* A :class:`Scorecard` is session-scoped (its ``session_id`` is the single
  source of truth for the session being reported). All detections in the
  scorecard therefore attach to one Langfuse Trace per export call.
* Each :class:`TraceEvent` becomes a child span of one root span on that Trace. ``TraceEvents``
  on other sessions are ignored to keep the export aligned with the
  scorecard the caller actually passed in.
* Each :class:`Detection` becomes a Score attached to that Trace.
* L1-L3 taxonomy chain goes into ``Score.metadata`` so callers can filter
  or surface it in Langfuse's UI metadata panel.
* All-or-nothing per detection: if a single Detection mapping raises, we
  capture it in :attr:`ExportResult.errors` and continue with the next.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterNetworkError,
    ExportResult,
)

from sahajiva.safety_toolkit.exporters.langfuse._mapping import (
    detection_to_score_kwargs,
    trace_event_to_observation_kwargs,
)

if TYPE_CHECKING:
    from langfuse import Langfuse


def _langfuse_client_factory(**kwargs: Any) -> Langfuse:
    """Wraps the Langfuse SDK constructor so tests can monkeypatch."""
    # Local import: only resolved when the exporter is actually instantiated,
    # so importing the module does not require the Langfuse SDK at parse time.
    from langfuse import Langfuse

    return Langfuse(**kwargs)


class LangfuseExporter:
    """Exports a :class:`Scorecard` + optional :class:`TraceEvent`s into Langfuse."""

    vendor: str = "langfuse"

    def __init__(
        self,
        *,
        host: str,
        public_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        """Construct the exporter.

        Auth: pass ``public_key`` / ``secret_key`` explicitly OR rely on the
        Langfuse SDK's env-var auto-pickup (``LANGFUSE_PUBLIC_KEY`` /
        ``LANGFUSE_SECRET_KEY``).
        """
        self._host = host
        client_kwargs: dict[str, Any] = {"host": host}
        if public_key is not None:
            client_kwargs["public_key"] = public_key
        if secret_key is not None:
            client_kwargs["secret_key"] = secret_key
        try:
            self._client = _langfuse_client_factory(**client_kwargs)
        except Exception as exc:
            # Construction failures are uniformly surfaced as auth errors at
            # the boundary; the Langfuse SDK does not differentiate auth-vs-
            # network failure at construction time.
            raise ExporterAuthError(vendor=self.vendor, message=str(exc)) from exc

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        """Push scorecard + traces to Langfuse. Returns :class:`ExportResult`."""
        errors: list[dict[str, Any]] = []
        exported_count = 0
        session_id = scorecard.session_id

        # Filter trace events to the session under report so cross-session
        # events the caller happened to include are not silently leaked.
        materialized_traces = [
            event
            for event in (list(traces) if traces is not None else [])
            if event.session_id == session_id
        ]

        # One Trace per export call (Scorecards are session-scoped).
        trace_id = self._export_trace(session_id, materialized_traces, errors)

        for index, detection in enumerate(scorecard.detections):
            try:
                kwargs = detection_to_score_kwargs(detection)
                kwargs["trace_id"] = trace_id
                self._client.create_score(**kwargs)
                exported_count += 1
            except Exception as exc:
                errors.append(
                    {
                        "code": "E1103",
                        "message": (
                            f"failed to export Detection {index} ({detection.action_id}): {exc}"
                        ),
                        "type": "ExporterMappingError",
                    }
                )

        try:
            self._client.flush()
        except Exception as exc:
            errors.append(
                {
                    "code": "E1102",
                    "message": f"langfuse flush failed: {exc}",
                    "type": "ExporterNetworkError",
                }
            )

        return ExportResult(
            success=len(errors) == 0,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=errors,
            details={
                "langfuse_host": self._host,
                "trace_ids": [trace_id],
            },
        )

    def _export_trace(
        self,
        session_id: str,
        events: list[TraceEvent],
        errors: list[dict[str, Any]],
    ) -> str:
        """Create the Trace (root span plus one child per event) and return its id."""
        from langfuse import propagate_attributes  # local import, as in the factory

        name = f"safety-toolkit-eval-{session_id}"
        with propagate_attributes(session_id=session_id, trace_name=name):
            try:
                trace_id = self._client.create_trace_id()
                root = self._client.start_observation(
                    trace_context={"trace_id": trace_id},
                    name=name,
                    metadata={"sahajiva.safety_toolkit.scorecard.session_id": session_id},
                )
            except Exception as exc:
                raise ExporterNetworkError(vendor=self.vendor, message=str(exc)) from exc

            for event in events:
                try:
                    root.start_observation(**trace_event_to_observation_kwargs(event)).end()
                except Exception as exc:
                    errors.append(
                        {
                            "code": "E1103",
                            "message": f"failed to map TraceEvent turn {event.turn_id}: {exc}",
                            "type": "ExporterMappingError",
                        }
                    )
            root.end()
        return trace_id
