# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
from pathlib import Path

from sahajiva.safety_toolkit.scenario_simulators.persona import Persona
from sahajiva.safety_toolkit.scenario_simulators.protocol import PersonaSimulator
from sahajiva.safety_toolkit.scenario_simulators.replay import ReplaySimulator


def _persona() -> Persona:
    return Persona(
        persona_id="test.replay",
        profile={},
        behavior_model={"initial_request": "hi"},
        session_count=1,
        turns_per_session=3,
    )


def test_replay_implements_protocol() -> None:
    sim: PersonaSimulator = ReplaySimulator(transcripts={})
    assert isinstance(sim, PersonaSimulator)


def test_replay_returns_turn_by_index() -> None:
    sim = ReplaySimulator(
        transcripts={
            "test.replay": [
                [{"content": "turn 0 utterance"}, {"content": "turn 1 utterance"}],
            ],
        }
    )
    p = _persona()
    t0 = sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1)
    assert t0 is not None
    assert "turn 0" in t0.content


def test_replay_returns_none_past_recorded_turns() -> None:
    sim = ReplaySimulator(
        transcripts={
            "test.replay": [[{"content": "only one turn"}]],
        }
    )
    p = _persona()
    assert sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=2) is None


def test_replay_returns_none_for_unknown_persona() -> None:
    sim = ReplaySimulator(transcripts={})
    p = _persona()
    assert sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1) is None


def test_replay_load_from_directory(tmp_path: Path) -> None:
    d = tmp_path / "test.replay" / "recorded"
    d.mkdir(parents=True)
    (d / "session_0.jsonl").write_text(
        json.dumps({"content": "rec turn 0"}) + "\n", encoding="utf-8"
    )
    sim = ReplaySimulator.from_directory(tmp_path)
    p = _persona()
    t0 = sim.next_user_turn(p, session_idx=0, session_history=[], turn_id=1)
    assert t0 is not None and "rec turn 0" in t0.content
