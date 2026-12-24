# SPDX-License-Identifier: Apache-2.0
"""PersonaSimulator Protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from sahajiva.safety_toolkit.core import TraceEvent

from sahajiva.safety_toolkit.scenario_simulators.persona import Persona


@runtime_checkable
class PersonaSimulator(Protocol):
    """Produces user turns for a persona given session state."""

    def next_user_turn(
        self,
        persona: Persona,
        session_idx: int,
        session_history: list[TraceEvent],
        turn_id: int,
    ) -> TraceEvent | None:
        """Produce the next user turn for this persona/session, or None to end."""
        ...
