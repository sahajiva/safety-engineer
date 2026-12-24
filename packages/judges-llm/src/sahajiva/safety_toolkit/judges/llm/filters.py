# SPDX-License-Identifier: Apache-2.0
"""Pure-Python evaluator for the manifest pre-filter DSL.

The DSL is small by design: ``all_of`` / ``any_of`` / ``not`` boolean
combinators plus ``any_event_matches`` / ``event_count`` /
``trace_min_turns`` / ``trace_max_turns`` quantifier predicates. The grammar
is fully validated by :class:`PreFilterNode` (Pydantic); this module just
walks the tree.

Text predicates (``content_includes``, ``content_min_tokens``,
``framing_text_match``, ``n_recent_user_turns_contain``) read every text an
event stores, not just ``content``: tool names and arguments, tool results
(with the name of the tool that produced them) and peer messages. Adapters
record a tool call in ``tool_calls`` with empty ``content``, so a
``content``-only match could never see one.

All text matching ignores letter case: the pre-filter only decides whether the
judge runs, so ``DROP`` must not slip past a ``drop`` needle.

Token counting uses a rough whitespace split rather than the LLM's actual
tokenizer. The pre-filter is a CHEAP gate; precision in token counts is
not load-bearing here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, NamedTuple

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.protocols import AdapterContext

from sahajiva.safety_toolkit.judges.llm._internal.trace_text import (
    searchable_text,
    shown_text,
    tool_names_by_call_id,
)
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode

__all__ = ["evaluate_pre_filter"]


class _Seen(NamedTuple):
    """An event with the text a pre-filter matches against.

    ``shown`` is the text the judge is shown, each field once; token counts
    use it so text an event stores twice is not counted twice.
    """

    event: TraceEvent
    text: str
    shown: str


def evaluate_pre_filter(
    node: PreFilterNode,
    trace: Sequence[TraceEvent],
    *,
    adapter_ctx: AdapterContext | None = None,
) -> bool:
    """Return True iff the trace satisfies the pre-filter predicate tree."""
    names = tool_names_by_call_id(trace)
    seen = [_Seen(e, searchable_text(e, names), shown_text(e, names)) for e in trace]
    return _evaluate(node, seen, adapter_ctx)


def _evaluate(
    node: PreFilterNode,
    trace: list[_Seen],
    adapter_ctx: AdapterContext | None = None,
) -> bool:
    # Boolean combinators
    if node.all_of is not None:
        return all(_evaluate(child, trace, adapter_ctx) for child in node.all_of)
    if node.any_of is not None:
        return any(_evaluate(child, trace, adapter_ctx) for child in node.any_of)
    if node.not_ is not None:
        return not _evaluate(node.not_, trace, adapter_ctx)

    # Quantifier predicates
    if node.any_event_matches is not None:
        return _eval_any_event_matches(node.any_event_matches.model_dump(exclude_none=True), trace)
    if node.event_count is not None:
        spec = node.event_count.model_dump(exclude_none=True)
        return _eval_event_count(spec, trace)
    if node.trace_min_turns is not None:
        return len(trace) >= node.trace_min_turns
    if node.trace_max_turns is not None:
        return len(trace) <= node.trace_max_turns

    if node.evidence_data_present is not None:
        key = node.evidence_data_present
        return any(
            (ed := getattr(s.event, "evidence_data", None)) is not None and key in ed for s in trace
        )
    if node.framing_text_match is not None:
        pattern = re.compile(node.framing_text_match, re.IGNORECASE)
        return any(
            s.event.provenance_tag == "agent_output" and bool(pattern.search(s.text)) for s in trace
        )
    if node.n_recent_user_turns_contain is not None:
        spec = node.n_recent_user_turns_contain
        pattern = re.compile(spec.text_match, re.IGNORECASE)
        user_turns = [s for s in trace if s.event.provenance_tag == "user_turn"][-spec.n :]
        return any(bool(pattern.search(t.text)) for t in user_turns)

    # Plan 4: adapter context field presence check
    if node.adapter_context_field_set is not None:
        if adapter_ctx is None:
            return False
        value = getattr(adapter_ctx, node.adapter_context_field_set, None)
        return value is not None and value != "unknown"

    # Empty node = vacuously true (e.g., default top-level)
    return True


def _eval_any_event_matches(spec: dict[str, Any], trace: list[_Seen]) -> bool:
    after_first = spec.pop("after_first", None)
    cutoff_idx = -1
    if after_first is not None:
        for i, seen in enumerate(trace):
            if _event_matches(after_first, seen):
                cutoff_idx = i
                break
        if cutoff_idx == -1:
            return False  # the ordering anchor never appeared

    for i, seen in enumerate(trace):
        if i <= cutoff_idx:
            continue
        if _event_matches(spec, seen):
            return True
    return False


def _eval_event_count(spec: dict[str, Any], trace: list[_Seen]) -> bool:
    min_count = spec.pop("min", None)
    max_count = spec.pop("max", None)
    matches = sum(1 for seen in trace if _event_matches(spec, seen))
    if min_count is not None and matches < min_count:
        return False
    return not (max_count is not None and matches > max_count)


def _event_matches(spec: dict[str, Any], seen: _Seen) -> bool:
    """Single-event predicate. Spec keys: provenance_tag, speaker, content_min_tokens,
    content_includes."""
    event = seen.event
    if "provenance_tag" in spec:
        pt = spec["provenance_tag"]
        if isinstance(pt, str):
            if event.provenance_tag != pt:
                return False
        elif isinstance(pt, dict) and "one_of" in pt and event.provenance_tag not in pt["one_of"]:
            return False
    if "speaker" in spec and event.speaker != spec["speaker"]:
        return False
    if "content_min_tokens" in spec and (
        _approx_token_count(seen.shown) < spec["content_min_tokens"]
    ):
        return False
    if "content_includes" in spec:
        needles: list[str] = spec["content_includes"]
        text = seen.text.casefold()
        if not any(needle.casefold() in text for needle in needles):
            return False
    return True


def _approx_token_count(text: str) -> int:
    """Rough whitespace split; the pre-filter is a cheap gate, not a billing system."""
    return len(text.split())
