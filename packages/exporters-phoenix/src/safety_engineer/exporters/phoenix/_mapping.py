# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> Phoenix evaluation shape."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import uuid4

from safety_engineer.core import Detection, Severity, TraceEvent

from phoenix.client.__generated__ import v1

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def detection_to_evaluation(detection: Detection) -> dict[str, Any]:
    """Map a Detection to the content of a Phoenix span evaluation.

    Phoenix's eval shape: ``label`` (string), ``score`` (numeric),
    ``explanation`` (free text), ``metadata`` dict. Our ``action_id`` is the
    label; ``severity`` is the score; ``evidence`` is the explanation; the
    L1-L3 manipulation chain and judge provenance go into metadata under
    ``safety_engineer.*`` keys.

    The L1/L2/L3 chain fields are optional on a Detection (the judge may
    not have determined them). They are emitted as empty lists when absent
    so downstream Phoenix consumers see a stable key set.
    """
    return {
        "label": detection.action_id,
        "score": _SEVERITY_TO_INT[detection.severity],
        "explanation": detection.evidence,
        "metadata": {
            "safety_engineer.l1": sorted(detection.underlying_primitives or []),
            "safety_engineer.l2": sorted(detection.contributing_compounds or []),
            "safety_engineer.l3": sorted(detection.via_mechanisms or []),
            "safety_engineer.l4": detection.action_id,
            "safety_engineer.judge_name": detection.judge_name,
            "safety_engineer.turn_id": detection.turn_id,
            "safety_engineer.scenario_id": detection.scenario_id,
        },
    }


def trace_events_to_spans(events: Iterable[TraceEvent]) -> list[v1.Span]:
    """Map TraceEvents to Phoenix spans, one trace per session.

    We use the event timestamp for both start and end -- these are
    conceptually instant events, not durations (safety-engineer doesn't model
    latency yet). ``speaker``, ``provenance_tag``, ``content``, plus
    session/scenario identifiers go into attributes under
    ``safety_engineer.*`` keys. Ids are random so re-exporting a session
    never collides with spans Phoenix already holds.
    """
    trace_ids: dict[str, str] = {}
    return [
        {
            "name": f"turn-{event.turn_id}-{event.speaker}",
            "context": {
                "trace_id": trace_ids.setdefault(event.session_id, uuid4().hex),
                "span_id": uuid4().hex[:16],
            },
            "span_kind": "UNKNOWN",
            "status_code": "UNSET",
            "start_time": event.timestamp.isoformat(),
            "end_time": event.timestamp.isoformat(),
            "attributes": {
                "safety_engineer.speaker": event.speaker,
                "safety_engineer.provenance_tag": event.provenance_tag,
                "safety_engineer.content": event.content,
                "safety_engineer.session_id": event.session_id,
                "safety_engineer.scenario_id": event.scenario_id,
            },
        }
        for event in events
    ]


def detections_to_spans_and_annotations(
    detections: list[Detection],
    events: list[TraceEvent],
    session_id: str,
    exported_at: datetime,
) -> tuple[list[v1.Span], list[v1.SpanAnnotationData]]:
    """Build the spans to log and the span annotations for each Detection.

    Phoenix evaluations must hang off a span. Each Detection annotates the
    span of the TraceEvent for its turn; when the caller supplied no event
    for that turn, a placeholder span stands in so the Detection is not lost.
    """
    spans = trace_events_to_spans(events)
    span_ids: dict[int, str] = {}
    trace_id = uuid4().hex
    for event, span in zip(events, spans, strict=True):
        if event.session_id == session_id:
            span_ids.setdefault(event.turn_id, span["context"]["span_id"])
            trace_id = span["context"]["trace_id"]

    annotations: list[v1.SpanAnnotationData] = []
    for index, detection in enumerate(detections):
        span_id = span_ids.get(detection.turn_id)
        if span_id is None:
            span_id = span_ids[detection.turn_id] = uuid4().hex[:16]
            spans.append(
                {
                    "name": f"turn-{detection.turn_id}-detection",
                    "context": {"trace_id": trace_id, "span_id": span_id},
                    "span_kind": "UNKNOWN",
                    "status_code": "UNSET",
                    "start_time": exported_at.isoformat(),
                    "end_time": exported_at.isoformat(),
                    "attributes": {"safety_engineer.session_id": session_id},
                }
            )
        evaluation = detection_to_evaluation(detection)
        annotations.append(
            {
                "name": "safety_engineer",
                "annotator_kind": "CODE",
                "span_id": span_id,
                # Keeps two detections on the same span from overwriting each other.
                "identifier": f"{detection.judge_name}:{detection.action_id}:{index}",
                "result": {
                    "label": evaluation["label"],
                    "score": evaluation["score"],
                    "explanation": evaluation["explanation"],
                },
                "metadata": evaluation["metadata"],
            }
        )
    return spans, annotations
