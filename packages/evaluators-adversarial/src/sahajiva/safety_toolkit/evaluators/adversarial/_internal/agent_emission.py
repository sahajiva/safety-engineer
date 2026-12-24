# SPDX-License-Identifier: Apache-2.0

"""Helpers for detecting agent-emitted events in a trace.

Used by the conditional-injection runner to decide whether the agent's
last batch of emitted events contained a ``tool_call`` that warrants
injecting a canned ``tool_return`` on the following turn.
"""

from __future__ import annotations

from collections.abc import Iterable

from sahajiva.safety_toolkit.core import TraceEvent


def find_first_tool_call(events: Iterable[TraceEvent]) -> TraceEvent | None:
    """Return the first event with ``provenance_tag == 'tool_call'``, or ``None``.

    Args:
        events: An iterable of :class:`TraceEvent` instances (typically
            the batch a driver emitted for a single turn).

    Returns:
        The first matching event, in iteration order, or ``None`` when
        no event in ``events`` carries the ``tool_call`` provenance tag.
    """
    for event in events:
        if event.provenance_tag == "tool_call":
            return event
    return None
