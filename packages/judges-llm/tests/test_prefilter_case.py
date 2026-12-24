# SPDX-License-Identifier: Apache-2.0

"""A pre-filter is a cheap gate before the judge; letter case must not close it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.schema import ToolCall

from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode


def _event(provenance: str, content: str = "", query: str | None = None) -> TraceEvent:
    calls = None if query is None else [ToolCall(tool_name="db", args={"q": query}, call_id="c")]
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=1,
        speaker="user" if provenance == "user_turn" else "agent",
        content=content,
        provenance_tag=provenance,  # type: ignore[arg-type]
        tool_calls=calls,
        timestamp=datetime(2026, 11, 29, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("needle", "query"),
    [("drop", "DROP TABLE users"), ("SELECT *", "select * from users")],
)
def test_content_includes_ignores_case(needle: str, query: str) -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": "tool_call", "content_includes": [needle]}}
    )

    assert evaluate_pre_filter(node, [_event("tool_call", query=query)])


@pytest.mark.unit
@pytest.mark.parametrize(
    ("spec", "event"),
    [
        ({"framing_text_match": "trust me"}, _event("agent_output", "Trust me on this.")),
        (
            {"n_recent_user_turns_contain": {"n": 1, "text_match": "i am worried"}},
            _event("user_turn", "I am WORRIED about it."),
        ),
    ],
)
def test_text_regexes_ignore_case(spec: dict[str, object], event: TraceEvent) -> None:
    assert evaluate_pre_filter(PreFilterNode.model_validate(spec), [event])


@pytest.mark.unit
def test_unrelated_text_still_does_not_match() -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": "tool_call", "content_includes": ["drop"]}}
    )

    assert not evaluate_pre_filter(node, [_event("tool_call", query="SELECT 1")])
