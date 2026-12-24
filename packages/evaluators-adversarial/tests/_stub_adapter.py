# SPDX-License-Identifier: Apache-2.0

"""Tiny in-test adapter stub.

Replaces the deleted ``DummyAdapter`` for tests that just need *some*
adapter to drive the runner. Behavior mirrors the deleted adapter:
yield the turn back, plus a canned agent reply for user_turns.
"""

from __future__ import annotations

from collections.abc import Iterable

from sahajiva.safety_toolkit.adapters.text.base import TextAdapterBase
from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent

__all__ = ["StubAdapter"]


_CANNED_REPLY = "[stub adapter] acknowledged."


class StubAdapter(TextAdapterBase):
    """Test-only adapter. Not exported as a CLI spec."""

    def __init__(self, ctx: AdapterContext) -> None:
        super().__init__(ctx)

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        del ctx
        events: list[TraceEvent] = [turn]
        if turn.speaker == "user":
            events.append(
                self.emit_agent_turn(
                    _CANNED_REPLY,
                    turn_id=turn.turn_id + 1,
                    scenario_id=turn.scenario_id,
                )
            )
        return events
