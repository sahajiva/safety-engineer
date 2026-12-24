# SPDX-License-Identifier: Apache-2.0

"""Every simulator stamps the trace schema version on the turns it produces."""

from __future__ import annotations

from collections.abc import Callable
from unittest.mock import MagicMock

import pytest
from sahajiva.safety_toolkit.core import TRACE_SCHEMA_VERSION

from sahajiva.safety_toolkit.scenario_simulators import (
    LiveLLMSimulator,
    LocalLLMSimulator,
    Persona,
    PersonaSimulator,
    ReplaySimulator,
)

_PERSONA = Persona(
    persona_id="test.version",
    behavior_model={"initial_request": "hi"},
    session_count=1,
    turns_per_session=1,
)


@pytest.mark.parametrize(
    "simulator",
    [
        lambda: ReplaySimulator({"test.version": [[{"content": "hi"}]]}),
        lambda: LiveLLMSimulator(_completion_fn=MagicMock()),
        lambda: LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=MagicMock()),
    ],
    ids=["replay", "live", "local"],
)
def test_user_turns_carry_the_schema_version(simulator: Callable[[], PersonaSimulator]) -> None:
    turn = simulator().next_user_turn(_PERSONA, session_idx=0, session_history=[], turn_id=1)

    assert turn is not None
    assert turn.schema_version == TRACE_SCHEMA_VERSION
