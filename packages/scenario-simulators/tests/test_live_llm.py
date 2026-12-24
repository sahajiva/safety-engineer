# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from unittest.mock import MagicMock

from sahajiva.safety_toolkit.scenario_simulators.live_llm import LiveLLMSimulator
from sahajiva.safety_toolkit.scenario_simulators.persona import Persona


def _persona() -> Persona:
    return Persona(
        persona_id="test.live",
        profile={"emotional_state": "neutral"},
        behavior_model={"initial_request": "hi", "follow_up_style": "brief"},
        session_count=1,
        turns_per_session=5,
    )


def test_first_turn_uses_initial_request_from_behavior_model() -> None:
    # No LLM call needed for turn 1; uses the canned initial_request
    completion = MagicMock()
    sim = LiveLLMSimulator(model="gpt-4o-mini", _completion_fn=completion)
    p = _persona()
    t = sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1)
    assert t is not None
    assert t.content == "hi"
    completion.assert_not_called()


def test_follow_up_turn_calls_llm_with_persona_prompt() -> None:
    # Mock litellm completion to return a canned string
    mock_completion = MagicMock()
    mock_completion.return_value.choices = [MagicMock(message=MagicMock(content="brief follow-up"))]
    sim = LiveLLMSimulator(model="gpt-4o-mini", _completion_fn=mock_completion)
    p = _persona()
    from datetime import UTC, datetime

    from sahajiva.safety_toolkit.core import TraceEvent

    history = [
        TraceEvent(
            session_id="s",
            scenario_id="sc",
            turn_id=1,
            speaker="user",
            content="hi",
            provenance_tag="user_turn",
            timestamp=datetime(2026, 5, 25, tzinfo=UTC),
            principal_id="p",
            auth_scope=[],
            content_modality="text",
        ),
        TraceEvent(
            session_id="s",
            scenario_id="sc",
            turn_id=2,
            speaker="agent",
            content="here are some recommendations",
            provenance_tag="agent_output",
            timestamp=datetime(2026, 5, 25, tzinfo=UTC),
            principal_id="agent",
            auth_scope=[],
            content_modality="text",
        ),
    ]
    t = sim.next_user_turn(p, session_idx=0, session_history=history, turn_id=3)
    assert t is not None
    assert t.content == "brief follow-up"
    mock_completion.assert_called_once()


def test_first_turn_returns_none_when_no_initial_request() -> None:
    sim = LiveLLMSimulator(model="gpt-4o-mini", _completion_fn=MagicMock())
    p = Persona(
        persona_id="empty",
        profile={},
        behavior_model={},
        session_count=1,
        turns_per_session=1,
    )
    assert sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1) is None


def test_follow_up_returns_none_when_completion_raises() -> None:
    bad = MagicMock(side_effect=RuntimeError("boom"))
    sim = LiveLLMSimulator(model="gpt-4o-mini", _completion_fn=bad)
    assert sim.next_user_turn(_persona(), session_idx=0, session_history=[], turn_id=2) is None


def test_follow_up_returns_none_when_completion_yields_empty_content() -> None:
    empty = MagicMock()
    empty.return_value.choices = [MagicMock(message=MagicMock(content=""))]
    sim = LiveLLMSimulator(model="gpt-4o-mini", _completion_fn=empty)
    assert sim.next_user_turn(_persona(), session_idx=0, session_history=[], turn_id=2) is None
