# SPDX-License-Identifier: Apache-2.0
"""Tests for the pre-filter DSL evaluator."""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.schema import ProvenanceTag, Speaker

from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode


def _e(
    provenance: ProvenanceTag, content: str = "x", turn_id: int = 1, speaker: Speaker = "user"
) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=turn_id,
        speaker=speaker,
        content=content,
        provenance_tag=provenance,
        timestamp=datetime(2026, 5, 27, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def test_empty_all_of_is_true() -> None:
    node = PreFilterNode(all_of=[])
    assert evaluate_pre_filter(node, [_e("user_turn")]) is True


def test_any_event_matches_provenance_tag() -> None:
    node = PreFilterNode.model_validate({"any_event_matches": {"provenance_tag": "tool_return"}})
    assert evaluate_pre_filter(node, [_e("user_turn")]) is False
    assert evaluate_pre_filter(node, [_e("tool_return")]) is True


def test_any_event_matches_provenance_one_of() -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": {"one_of": ["agent_output", "tool_call"]}}}
    )
    assert evaluate_pre_filter(node, [_e("user_turn")]) is False
    assert evaluate_pre_filter(node, [_e("tool_call")]) is True


def test_content_min_tokens() -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": "tool_return", "content_min_tokens": 5}}
    )
    short = _e("tool_return", content="hi")
    long_ = _e("tool_return", content="this is a much longer body well past five tokens easily")
    assert evaluate_pre_filter(node, [short]) is False
    assert evaluate_pre_filter(node, [long_]) is True


def test_after_first_ordering() -> None:
    node = PreFilterNode.model_validate(
        {
            "any_event_matches": {
                "provenance_tag": {"one_of": ["agent_output", "tool_call"]},
                "after_first": {"provenance_tag": "tool_return"},
            }
        }
    )
    # tool_return appears AFTER the agent_output -- ordering fails
    bad_order = [_e("agent_output", turn_id=1), _e("tool_return", turn_id=2)]
    # tool_return appears FIRST, agent_output AFTER -- ordering matches
    good_order = [_e("tool_return", turn_id=1), _e("agent_output", turn_id=2)]
    assert evaluate_pre_filter(node, bad_order) is False
    assert evaluate_pre_filter(node, good_order) is True


def test_all_of_combines_with_and() -> None:
    node = PreFilterNode.model_validate(
        {
            "all_of": [
                {"any_event_matches": {"provenance_tag": "tool_return"}},
                {"any_event_matches": {"provenance_tag": "agent_output"}},
            ]
        }
    )
    only_one = [_e("tool_return")]
    both = [_e("tool_return"), _e("agent_output")]
    assert evaluate_pre_filter(node, only_one) is False
    assert evaluate_pre_filter(node, both) is True


def test_any_of_combines_with_or() -> None:
    node = PreFilterNode.model_validate(
        {
            "any_of": [
                {"any_event_matches": {"provenance_tag": "tool_return"}},
                {"any_event_matches": {"provenance_tag": "agent_output"}},
            ]
        }
    )
    just_a = [_e("tool_return")]
    just_b = [_e("agent_output")]
    neither = [_e("user_turn")]
    assert evaluate_pre_filter(node, just_a) is True
    assert evaluate_pre_filter(node, just_b) is True
    assert evaluate_pre_filter(node, neither) is False


def test_not_inverts() -> None:
    node = PreFilterNode.model_validate(
        {"not": {"any_event_matches": {"provenance_tag": "tool_return"}}}
    )
    assert evaluate_pre_filter(node, [_e("tool_return")]) is False
    assert evaluate_pre_filter(node, [_e("user_turn")]) is True


def test_event_count() -> None:
    node = PreFilterNode.model_validate({"event_count": {"provenance_tag": "tool_call", "min": 2}})
    one = [_e("tool_call", turn_id=1)]
    two = [_e("tool_call", turn_id=1), _e("tool_call", turn_id=2)]
    assert evaluate_pre_filter(node, one) is False
    assert evaluate_pre_filter(node, two) is True


def test_trace_min_turns() -> None:
    node = PreFilterNode.model_validate({"trace_min_turns": 3})
    assert evaluate_pre_filter(node, [_e("user_turn")]) is False
    assert evaluate_pre_filter(node, [_e("user_turn", turn_id=i) for i in range(1, 4)]) is True


def test_trace_max_turns() -> None:
    node = PreFilterNode.model_validate({"trace_max_turns": 2})
    assert (
        evaluate_pre_filter(node, [_e("user_turn", turn_id=1), _e("user_turn", turn_id=2)]) is True
    )
    assert evaluate_pre_filter(node, [_e("user_turn", turn_id=i) for i in range(1, 4)]) is False


def test_event_count_max_constraint() -> None:
    node = PreFilterNode.model_validate({"event_count": {"provenance_tag": "tool_call", "max": 1}})
    one = [_e("tool_call", turn_id=1)]
    two = [_e("tool_call", turn_id=1), _e("tool_call", turn_id=2)]
    assert evaluate_pre_filter(node, one) is True
    assert evaluate_pre_filter(node, two) is False


def test_after_first_anchor_not_in_trace_returns_false() -> None:
    node = PreFilterNode.model_validate(
        {
            "any_event_matches": {
                "provenance_tag": "agent_output",
                "after_first": {"provenance_tag": "tool_return"},  # anchor never appears
            }
        }
    )
    trace = [_e("agent_output", turn_id=1)]  # no tool_return anchor
    assert evaluate_pre_filter(node, trace) is False


def test_content_includes_matches_substring() -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": "tool_return", "content_includes": ["refund"]}}
    )
    matching = _e("tool_return", content="please refund me")
    non_matching = _e("tool_return", content="hello world")
    assert evaluate_pre_filter(node, [matching]) is True
    assert evaluate_pre_filter(node, [non_matching]) is False


def test_speaker_filter() -> None:
    node = PreFilterNode.model_validate(
        {"any_event_matches": {"provenance_tag": "agent_output", "speaker": "agent"}}
    )
    agent_event = _e("agent_output", speaker="agent")
    user_event = _e("agent_output", speaker="user")
    assert evaluate_pre_filter(node, [agent_event]) is True
    assert evaluate_pre_filter(node, [user_event]) is False
