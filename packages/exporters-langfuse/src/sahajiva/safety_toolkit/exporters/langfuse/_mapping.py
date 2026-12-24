# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> Langfuse SDK kwargs.

Kept separate from ``exporter.py`` so the mapping is independently testable
without any Langfuse SDK mock. The exporter class is a thin client
wrapper; this module is where domain translation lives.
"""

from __future__ import annotations

from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity, TraceEvent

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def severity_to_numeric(severity: Severity) -> int:
    """Translate framework severity tier to Langfuse NUMERIC Score value."""
    return _SEVERITY_TO_INT[severity]


def detection_to_score_kwargs(detection: Detection) -> dict[str, Any]:
    """Translate a :class:`Detection` to ``langfuse.Langfuse.create_score(**kwargs)``.

    The Score's name is the L4 action_id (e.g. ``"Tcl16"``). The value is the
    severity tier as an integer 1/2/3 (Langfuse's NUMERIC ``data_type``
    supports range scoring). The comment is the ``evidence`` excerpt for
    human-readable inline context. The L1-L3 taxonomy chain plus judge
    metadata go into ``Score.metadata`` under ``sahajiva.safety_toolkit.*`` keys so
    callers can deep-link or filter on them.

    The L1/L2/L3 chain fields on ``Detection`` are optional (``None`` means
    "judge did not determine these"); when ``None`` they are surfaced as an
    empty list in metadata so downstream consumers can iterate uniformly.
    """
    return {
        "name": detection.action_id,
        "value": severity_to_numeric(detection.severity),
        "data_type": "NUMERIC",
        "comment": detection.evidence,
        "metadata": {
            "sahajiva.safety_toolkit.taxonomy.l1": sorted(detection.underlying_primitives or []),
            "sahajiva.safety_toolkit.taxonomy.l2": sorted(detection.contributing_compounds or []),
            "sahajiva.safety_toolkit.taxonomy.l3": sorted(detection.via_mechanisms or []),
            "sahajiva.safety_toolkit.taxonomy.l4": detection.action_id,
            "sahajiva.safety_toolkit.judge_name": detection.judge_name,
            "sahajiva.safety_toolkit.turn_id": detection.turn_id,
            "sahajiva.safety_toolkit.scenario_id": detection.scenario_id,
        },
    }


def trace_event_to_observation_kwargs(event: TraceEvent) -> dict[str, Any]:
    """Translate a :class:`TraceEvent` to ``LangfuseSpan.start_observation(**kwargs)``.

    Each ``TraceEvent`` becomes one Langfuse Observation. The naming
    convention ``turn-<turn_id>-<speaker>`` makes the Langfuse trace view
    readable at a glance. ``tool_return`` content goes to ``output``
    (Langfuse convention for "what a step produced"); everything else goes
    to ``input``. ``provenance_tag`` goes into metadata so judges-side
    consumers can reconstruct the conversation flow. The SDK does not accept
    a start time, so the event timestamp is carried in metadata too.
    """
    # Map "tool" speaker (the canonical name for tool_return events) to the
    # shorter "tool" label that appears in the test naming convention.
    speaker_label = "tool" if event.speaker == "tool" else event.speaker
    name = f"turn-{event.turn_id}-{speaker_label}"
    is_output_side = event.provenance_tag == "tool_return"
    return {
        "name": name,
        "input": None if is_output_side else event.content,
        "output": event.content if is_output_side else None,
        "metadata": {
            "sahajiva.safety_toolkit.provenance_tag": event.provenance_tag,
            "sahajiva.safety_toolkit.timestamp": event.timestamp.isoformat(),
            "sahajiva.safety_toolkit.session_id": event.session_id,
            "sahajiva.safety_toolkit.scenario_id": event.scenario_id,
        },
    }
