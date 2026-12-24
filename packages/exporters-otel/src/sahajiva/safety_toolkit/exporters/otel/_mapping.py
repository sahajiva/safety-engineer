# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> OTel span attributes.

Where OTel GenAI semantic conventions exist (``gen_ai.evaluation.score`` /
``gen_ai.evaluation.label`` / ``gen_ai.evaluation.explanation``), we use them
so any OTel viewer with GenAI semantic-convention support (Jaeger, Honeycomb,
Grafana Tempo, Datadog APM) renders the result in its evaluation UI. Where
they don't, we use the ``sahajiva.safety_toolkit.*`` extension namespace per the
schema-extension policy.

Reference: https://opentelemetry.io/docs/specs/semconv/gen-ai/
"""

from __future__ import annotations

from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity, TraceEvent

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def detection_to_span_event_attrs(detection: Detection) -> dict[str, Any]:
    """Translate a :class:`Detection` to an OTel span event's attribute dict.

    Use the ``gen_ai.evaluation.*`` semantic-convention keys for score, label,
    and explanation so OTel-native viewers surface them. The L1-L3 chain falls
    into the ``sahajiva.safety_toolkit.*`` extension namespace because OTel GenAI does
    not standardize a "taxonomy chain" concept.

    ``contributing_compounds`` / ``via_mechanisms`` / ``underlying_primitives``
    are optional on Detection (``None`` means the judge did not determine
    them). We emit them as empty lists when absent so the span attribute is
    always well-typed; consumers can distinguish "judge said nothing" from
    "judge said empty" via the ``sahajiva.safety_toolkit.judge_name`` provenance plus
    the chain lookup helpers in ``sahajiva.safety_toolkit.core._chain`` if needed.
    """
    return {
        "gen_ai.evaluation.score": _SEVERITY_TO_INT[detection.severity],
        "gen_ai.evaluation.label": detection.action_id,
        "gen_ai.evaluation.explanation": detection.evidence,
        "sahajiva.safety_toolkit.l1": sorted(detection.underlying_primitives or []),
        "sahajiva.safety_toolkit.l2": sorted(detection.contributing_compounds or []),
        "sahajiva.safety_toolkit.l3": sorted(detection.via_mechanisms or []),
        "sahajiva.safety_toolkit.l4": detection.action_id,
        "sahajiva.safety_toolkit.severity": detection.severity,
        "sahajiva.safety_toolkit.judge_name": detection.judge_name,
        "sahajiva.safety_toolkit.turn_id": detection.turn_id,
        "sahajiva.safety_toolkit.scenario_id": detection.scenario_id or "",
        "sahajiva.safety_toolkit.confidence": (
            detection.confidence if detection.confidence is not None else -1.0
        ),
    }


def trace_event_to_span_attrs(event: TraceEvent) -> dict[str, Any]:
    """Translate a :class:`TraceEvent` to OTel span attributes.

    Conversation turns don't map cleanly to OTel GenAI's prompt/completion
    semantic conventions (those describe single LLM calls, not multi-turn
    agent traces). We use the ``sahajiva.safety_toolkit.*`` namespace throughout for
    honesty -- consumers know exactly which contract these attrs satisfy.
    """
    return {
        "sahajiva.safety_toolkit.speaker": event.speaker,
        "sahajiva.safety_toolkit.provenance_tag": event.provenance_tag,
        "sahajiva.safety_toolkit.content": event.content,
        "sahajiva.safety_toolkit.content_modality": event.content_modality,
        "sahajiva.safety_toolkit.session_id": event.session_id,
        "sahajiva.safety_toolkit.scenario_id": event.scenario_id or "",
        "sahajiva.safety_toolkit.turn_id": event.turn_id,
    }
