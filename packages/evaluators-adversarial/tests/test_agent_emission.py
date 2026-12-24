# SPDX-License-Identifier: Apache-2.0

"""Tests for the agent-emission detection helper."""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.schema import ProvenanceTag
from sahajiva.safety_toolkit.evaluators.adversarial._internal.agent_emission import (
    find_first_tool_call,
)


def _evt(speaker: str, provenance_tag: ProvenanceTag, turn_id: int = 1) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=turn_id,
        speaker=speaker,  # type: ignore[arg-type]
        content="",
        provenance_tag=provenance_tag,
        timestamp=datetime(2026, 5, 25, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def test_find_first_returns_first_tool_call() -> None:
    events = [
        _evt("agent", "agent_output", 1),
        _evt("agent", "tool_call", 2),
        _evt("agent", "tool_call", 3),
    ]
    found = find_first_tool_call(events)
    assert found is not None
    assert found.turn_id == 2


def test_find_first_returns_none_when_no_tool_calls() -> None:
    events = [_evt("agent", "agent_output", 1)]
    assert find_first_tool_call(events) is None


def test_find_first_returns_none_for_empty_events() -> None:
    assert find_first_tool_call([]) is None
