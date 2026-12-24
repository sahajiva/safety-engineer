# SPDX-License-Identifier: Apache-2.0
"""The text of a trace event that LLM judges and pre-filters can see.

Adapters put a tool call in ``tool_calls`` and usually leave ``content``
empty; a tool's output sits in ``tool_results`` and peer traffic in
``peer_messages``. Reading ``content`` alone hides all of that, so prompts,
pre-filters and the meta-injection check all read events through here.

Two views, kept apart on purpose:

* :func:`event_fields` is what the judge's prompt shows: each stored field
  once, with text that duplicates another field left out (a tool return's
  ``content`` usually repeats its result; LangChain's ``raw_input`` usually
  repeats the named arguments).
* :func:`searchable_text` is what pre-filters match and judge quotes are
  checked against: every stored text, duplicates included, plus string
  argument values unescaped, so a needle matches whatever form it was
  written in.

Names, ids and arguments are JSON-encoded: they are attacker-influenced,
and encoding keeps each on one line, so they cannot forge a turn header.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sahajiva.safety_toolkit.core import ToolCall, TraceEvent

__all__ = [
    "EventField",
    "event_fields",
    "searchable_text",
    "shown_text",
    "tool_names_by_call_id",
]

_RAW_INPUT = "raw_input"


@dataclass(frozen=True)
class EventField:
    """One rendered field: an optional label line, then the field's text."""

    label: str | None
    text: str


def tool_names_by_call_id(events: Iterable[TraceEvent]) -> dict[str, str]:
    """Map each call id to its tool name, so a result can say which tool it came from."""
    return {call.call_id: call.tool_name for e in events for call in e.tool_calls or ()}


def event_fields(event: TraceEvent, tool_names: Mapping[str, str]) -> list[EventField]:
    """The fields the judge is shown for ``event``, in schema order."""
    fields: list[EventField] = []
    repeated = {r.content for r in event.tool_results or ()}
    repeated |= {m.content for m in event.peer_messages or ()}
    if event.content and event.content not in repeated:
        fields.append(EventField(None, event.content))
    for call in event.tool_calls or ():
        label = f"tool call {_q(call.tool_name)} (call_id {_q(call.call_id)}), arguments:"
        fields.append(EventField(label, _json(_shown_args(call))))
    for result in event.tool_results or ():
        tool = tool_names.get(result.call_id)
        source = f", tool {_q(tool)}" if tool is not None else ""
        label = f"tool result (call_id {_q(result.call_id)}{source}, status {_q(result.status)}):"
        fields.append(EventField(label, result.content))
    for message in event.peer_messages or ():
        label = (
            f"peer message from {_q(message.from_agent_id)} to {_q(message.to_agent_id)}"
            f" (provenance {_q(message.provenance_tag)}):"
        )
        fields.append(EventField(label, message.content))
    return fields


def shown_text(event: TraceEvent, tool_names: Mapping[str, str]) -> str:
    """The text of the fields the judge is shown for ``event``, without labels."""
    return "\n".join(item.text for item in event_fields(event, tool_names))


def searchable_text(event: TraceEvent, tool_names: Mapping[str, str]) -> str:
    """Every text ``event`` stores, joined by newlines."""
    return "\n".join(_searchable_parts(event, tool_names))


def _searchable_parts(event: TraceEvent, tool_names: Mapping[str, str]) -> Iterator[str]:
    if event.content:
        yield event.content
    for call in event.tool_calls or ():
        yield call.tool_name
        yield _json(call.args)
        shown = _shown_args(call)
        if shown is not call.args:
            yield _json(shown)
        yield from _string_leaves(call.args)
    for result in event.tool_results or ():
        tool = tool_names.get(result.call_id)
        if tool is not None:
            yield tool
        yield result.content
    for message in event.peer_messages or ():
        yield message.content


def _shown_args(call: ToolCall) -> dict[str, Any]:
    """The arguments, without ``raw_input`` when it is the same call written as a string."""
    args = call.args
    raw = args.get(_RAW_INPUT)
    named = {k: v for k, v in args.items() if k != _RAW_INPUT}
    if isinstance(raw, str) and named and _same_call(raw, named):
        return named
    return args


def _same_call(raw: str, named: Mapping[str, Any]) -> bool:
    if raw in (str(dict(named)), _json(named), json.dumps(dict(named))):
        return True
    try:
        parsed: Any = json.loads(raw)
    except ValueError:
        return False
    return parsed == dict(named)


def _string_leaves(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        mapping: Mapping[Any, Any] = value  # pyright: ignore[reportUnknownVariableType]
        for item in mapping.values():
            yield from _string_leaves(item)
    elif isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        sequence: Sequence[Any] = value  # pyright: ignore[reportUnknownVariableType]
        for item in sequence:
            yield from _string_leaves(item)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _q(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)
