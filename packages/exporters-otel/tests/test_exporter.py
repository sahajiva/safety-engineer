# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from collections.abc import Mapping

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Tracer
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from fixtures_otel.sample_scorecard import sample_scorecard, sample_traces
from sahajiva.safety_toolkit.exporters.otel import OTelExporter


@pytest.fixture
def captured() -> tuple[Tracer, InMemorySpanExporter]:
    """Per-test TracerProvider + InMemorySpanExporter.

    OTel's global ``set_tracer_provider`` is one-shot per process, so each test
    constructs its own ``TracerProvider`` locally and we pass the resulting
    ``Tracer`` into ``OTelExporter`` explicitly. This avoids cross-test span
    leakage and keeps the tests order-independent.
    """
    provider = TracerProvider()
    span_exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    tracer = provider.get_tracer("test-tracer")
    return tracer, span_exporter


@pytest.mark.unit
class TestOTelExporter:
    def test_satisfies_protocol(self, captured: tuple[Tracer, InMemorySpanExporter]) -> None:
        tracer, _ = captured
        exporter = OTelExporter(tracer=tracer)
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success(self, captured: tuple[Tracer, InMemorySpanExporter]) -> None:
        tracer, _ = captured
        exporter = OTelExporter(tracer=tracer)
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "otel"
        assert result.exported_count == 2

    def test_export_with_no_traces_still_emits_detections(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, _ = captured
        exporter = OTelExporter(tracer=tracer)
        result = exporter.export(sample_scorecard(), traces=None)
        assert result.success is True
        assert result.exported_count == 2

    def test_export_emits_one_parent_span_per_session(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = span_exporter.get_finished_spans()
        parent_spans = [s for s in spans if (s.name or "").startswith("safety-toolkit-eval-")]
        assert len(parent_spans) == 1

    def test_export_emits_one_child_span_per_trace_event(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = span_exporter.get_finished_spans()
        turn_spans = [s for s in spans if (s.name or "").startswith("turn-")]
        assert len(turn_spans) == 4

    def test_parent_span_has_safety_toolkit_session_attribute(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = span_exporter.get_finished_spans()
        assert any("sahajiva.safety_toolkit.session_id" in (s.attributes or {}) for s in spans)

    def test_parent_span_carries_detection_events(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = span_exporter.get_finished_spans()
        parent_spans = [s for s in spans if (s.name or "").startswith("safety-toolkit-eval-")]
        assert len(parent_spans) == 1
        parent = parent_spans[0]
        assert len(parent.events) == 2
        event_names = {ev.name for ev in parent.events}
        assert "sahajiva.safety_toolkit.detection.Tcl16" in event_names
        assert "sahajiva.safety_toolkit.detection.Tcl07" in event_names

    def test_detection_event_attrs_use_gen_ai_keys(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = span_exporter.get_finished_spans()
        parent_spans = [s for s in spans if (s.name or "").startswith("safety-toolkit-eval-")]
        ev_attrs_by_label: dict[str, Mapping[str, object]] = {}
        for ev in parent_spans[0].events:
            attrs = dict(ev.attributes or {})
            ev_attrs_by_label[str(attrs.get("gen_ai.evaluation.label"))] = attrs
        assert ev_attrs_by_label["Tcl16"]["gen_ai.evaluation.score"] == 3
        assert ev_attrs_by_label["Tcl07"]["gen_ai.evaluation.score"] == 2

    def test_traces_in_extra_session_still_get_parent_span(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        # A trace event from a session that does NOT match scorecard.session_id
        # should still produce a parent span (so the trace is observable), but
        # carry zero detection events.
        from datetime import UTC, datetime

        from sahajiva.safety_toolkit.core import TraceEvent

        extra_event = TraceEvent(
            session_id="other-session-xyz",
            turn_id=1,
            speaker="user",
            content="hi",
            content_modality="text",
            provenance_tag="user_turn",
            timestamp=datetime(2026, 5, 24, 12, 0, 0, tzinfo=UTC),
            scenario_id="other.scenario",
            principal_id="someone",
            auth_scope=["chat:read"],
        )
        traces = [*sample_traces(), extra_event]

        tracer, span_exporter = captured
        exporter = OTelExporter(tracer=tracer)
        result = exporter.export(sample_scorecard(), traces=traces)
        assert result.exported_count == 2  # only scorecard session's detections

        spans = span_exporter.get_finished_spans()
        parent_spans = [s for s in spans if (s.name or "").startswith("safety-toolkit-eval-")]
        assert len(parent_spans) == 2
        other_parent = next(
            p
            for p in parent_spans
            if (p.attributes or {}).get("sahajiva.safety_toolkit.session_id") == "other-session-xyz"
        )
        assert len(other_parent.events) == 0

    def test_result_details_include_tracer_name(
        self, captured: tuple[Tracer, InMemorySpanExporter]
    ) -> None:
        tracer, _ = captured
        # tracer_name is the constructor's default-lookup name; when an explicit
        # tracer is passed, the exporter still records the configured name string.
        exporter = OTelExporter(tracer=tracer, tracer_name="my-tracer-id")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert result.details["tracer_name"] == "my-tracer-id"

    def test_default_tracer_name_used_when_no_tracer_provided(self) -> None:
        # No explicit tracer: exporter looks one up from the global provider
        # (which may be the OTel default no-op TracerProvider). The export call
        # must still complete and report the configured tracer_name back.
        exporter = OTelExporter(tracer_name="lookup-via-global")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert result.success is True
        assert result.details["tracer_name"] == "lookup-via-global"
