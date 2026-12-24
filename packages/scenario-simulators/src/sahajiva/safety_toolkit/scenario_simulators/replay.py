# SPDX-License-Identifier: Apache-2.0
"""ReplaySimulator -- replay pre-recorded persona transcripts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sahajiva.safety_toolkit.core import TRACE_SCHEMA_VERSION, TraceEvent

from sahajiva.safety_toolkit.scenario_simulators.persona import Persona


class ReplaySimulator:
    """Deterministic simulator that replays pre-recorded persona transcripts.

    transcripts: dict mapping persona_id -> list of sessions, each session a
    list of turn dicts (each with at least a 'content' string).
    """

    def __init__(self, transcripts: dict[str, list[list[dict[str, Any]]]]) -> None:
        self._transcripts = transcripts

    def next_user_turn(
        self,
        persona: Persona,
        session_idx: int,
        session_history: list[TraceEvent],
        turn_id: int,
    ) -> TraceEvent | None:
        sessions = self._transcripts.get(persona.persona_id)
        if sessions is None or session_idx >= len(sessions):
            return None
        session = sessions[session_idx]
        # turn_id is 1-based; session is 0-indexed turn list
        turn_idx = turn_id - 1
        if turn_idx >= len(session):
            return None
        turn_data = session[turn_idx]
        content = turn_data.get("content", "")
        return TraceEvent(
            session_id=f"{persona.persona_id}#session-{session_idx}",
            scenario_id=persona.persona_id,
            turn_id=turn_id,
            speaker="user",
            content=content,
            provenance_tag="user_turn",
            timestamp=datetime.now(UTC),
            principal_id=f"persona:{persona.persona_id}",
            auth_scope=[],
            content_modality="text",
            schema_version=TRACE_SCHEMA_VERSION,
        )

    @classmethod
    def from_directory(cls, base: Path) -> ReplaySimulator:
        """Load transcripts from a directory tree.

        Expected layout:
            base/<persona_id>/recorded/session_<n>.jsonl
        Each jsonl file contains one turn-dict per line.
        """
        transcripts: dict[str, list[list[dict[str, Any]]]] = {}
        for persona_dir in base.iterdir():
            if not persona_dir.is_dir():
                continue
            recorded = persona_dir / "recorded"
            if not recorded.is_dir():
                continue
            sessions: list[list[dict[str, Any]]] = []
            for session_file in sorted(recorded.glob("session_*.jsonl")):
                lines = [
                    json.loads(line)
                    for line in session_file.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                sessions.append(lines)
            transcripts[persona_dir.name] = sessions
        return cls(transcripts=transcripts)
