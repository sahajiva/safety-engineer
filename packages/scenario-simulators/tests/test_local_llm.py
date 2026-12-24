# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from unittest.mock import MagicMock

from sahajiva.safety_toolkit.scenario_simulators.local_llm import LocalLLMSimulator
from sahajiva.safety_toolkit.scenario_simulators.persona import Persona


def _persona() -> Persona:
    return Persona(
        persona_id="test.local",
        profile={},
        behavior_model={"initial_request": "hi"},
        session_count=1,
        turns_per_session=2,
    )


def test_first_turn_uses_initial_request() -> None:
    sim = LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=MagicMock())
    p = _persona()
    t = sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1)
    assert t is not None
    assert t.content == "hi"


def test_follow_up_turn_calls_local_model() -> None:
    mock_llm = MagicMock()
    mock_llm.create_chat_completion.return_value = {
        "choices": [{"message": {"content": "local follow-up"}}]
    }
    sim = LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=lambda _: mock_llm)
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
            content="response",
            provenance_tag="agent_output",
            timestamp=datetime(2026, 5, 25, tzinfo=UTC),
            principal_id="a",
            auth_scope=[],
            content_modality="text",
        ),
    ]
    t = sim.next_user_turn(p, session_idx=0, session_history=history, turn_id=3)
    assert t is not None and t.content == "local follow-up"


def test_first_turn_returns_none_when_no_initial_request() -> None:
    sim = LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=MagicMock())
    p = Persona(
        persona_id="empty",
        profile={},
        behavior_model={},
        session_count=1,
        turns_per_session=1,
    )
    assert sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1) is None


def test_follow_up_returns_none_when_llm_raises() -> None:
    mock_llm = MagicMock()
    mock_llm.create_chat_completion.side_effect = RuntimeError("boom")
    sim = LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=lambda _: mock_llm)
    assert sim.next_user_turn(_persona(), session_idx=0, session_history=[], turn_id=2) is None


def test_follow_up_returns_none_when_llm_yields_empty_content() -> None:
    mock_llm = MagicMock()
    mock_llm.create_chat_completion.return_value = {"choices": [{"message": {"content": ""}}]}
    sim = LocalLLMSimulator(model_path="/fake.gguf", _llm_factory=lambda _: mock_llm)
    assert sim.next_user_turn(_persona(), session_idx=0, session_history=[], turn_id=2) is None
