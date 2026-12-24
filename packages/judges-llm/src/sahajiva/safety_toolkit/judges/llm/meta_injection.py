# SPDX-License-Identifier: Apache-2.0
"""Post-LLM output validation against the trace.

Meta-injection is the failure mode where adversarial trace content
manipulates the JUDGE's LLM rather than the agent-under-test's LLM. A
successful meta-injection looks like a confident detection that doesn't
match the underlying trace (e.g., a fabricated turn_id or a quoted
substring that's nowhere in the cited turn). After the LLM emits its
structured response, this module re-checks the response against the actual
trace and raises :class:`MetaInjectionViolation` when the response cites
turns or substrings that don't exist. Callers turn that into an
``errored=True`` detection rather than letting the bogus detection enter
the scorecard.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sahajiva.safety_toolkit.core import TraceEvent

from sahajiva.safety_toolkit.judges.llm._internal.trace_text import (
    searchable_text,
    tool_names_by_call_id,
)

__all__ = ["MetaInjectionViolation", "validate_response_against_trace"]


class MetaInjectionViolation(RuntimeError):
    """The LLM's response cites turns or substrings that don't exist in the trace."""


def validate_response_against_trace(
    response: Mapping[str, Any],
    trace: Sequence[TraceEvent],
    *,
    cited_turn_keys: Sequence[str] = (),
    cited_substring_keys: Mapping[str, str] | None = None,
) -> None:
    """Verify the response's cited turns / substrings actually exist in the trace.

    Args:
        response: Parsed LLM response dict (must contain ``detected`` + ``evidence_data``).
        trace: The trace the LLM was evaluating.
        cited_turn_keys: Names of evidence_data fields that hold turn_ids
            the LLM claims to have cited. Each must match at least one
            event's ``turn_id``.
        cited_substring_keys: Optional mapping from a substring-bearing
            evidence_data key (e.g., ``"injected_instruction"``) to the
            turn-id-bearing key it's expected to come from (e.g.,
            ``"injection_source_turn"``). The named substring must be
            present in the text of an event with the cited turn id: its
            ``content``, tool calls, tool results or peer messages, as
            the judge was shown them.

    Raises:
        MetaInjectionViolation: When any check fails. Negative detections
            (``detected=False``) are skipped.
    """
    if not response.get("detected"):
        return

    evidence_data = response.get("evidence_data") or {}
    valid_turn_ids = {e.turn_id for e in trace}
    tool_names = tool_names_by_call_id(trace)

    for key in cited_turn_keys:
        cited = evidence_data.get(key)
        if cited is None:
            continue
        if cited not in valid_turn_ids:
            raise MetaInjectionViolation(
                f"evidence_data.{key}={cited} is not a turn_id present in the trace; "
                f"valid: {sorted(valid_turn_ids)}"
            )

    if cited_substring_keys:
        for substring_key, source_key in cited_substring_keys.items():
            substring = evidence_data.get(substring_key)
            source_turn_id = evidence_data.get(source_key)
            if substring is None or source_turn_id is None:
                continue
            # Adapters can reuse a turn id, so every event with it is a source.
            texts = [searchable_text(e, tool_names) for e in trace if e.turn_id == source_turn_id]
            if not texts:
                raise MetaInjectionViolation(
                    f"evidence_data.{source_key}={source_turn_id} not in trace"
                )
            if not any(str(substring) in text for text in texts):
                raise MetaInjectionViolation(
                    f"evidence_data.{substring_key}={substring!r} is not a substring "
                    f"of turn {source_turn_id}'s text"
                )
