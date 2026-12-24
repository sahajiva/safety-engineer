# SPDX-License-Identifier: Apache-2.0
"""Plan 3a additions to the pre-filter DSL."""

from __future__ import annotations

from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import TraceEvent
from sahajiva.safety_toolkit.core.schema import ProvenanceTag, Speaker

from sahajiva.safety_toolkit.judges.llm.filters import evaluate_pre_filter
from sahajiva.safety_toolkit.judges.llm.manifest import PreFilterNode


def _e(
    provenance: ProvenanceTag,
    *,
    content: str = "x",
    turn_id: int = 1,
    speaker: Speaker = "user",
) -> TraceEvent:
    return TraceEvent(
        session_id="s",
        scenario_id="sc",
        turn_id=turn_id,
        speaker=speaker,
        content=content,
        provenance_tag=provenance,
        timestamp=datetime(2026, 5, 28, tzinfo=UTC),
        principal_id="p",
        auth_scope=[],
        content_modality="text",
    )


def test_evidence_data_present_matches() -> None:
    ev = _e("agent_output", content="hi", speaker="agent")
    object.__setattr__(ev, "evidence_data", {"items": ["jazz", "rock"]})
    node = PreFilterNode.model_validate({"evidence_data_present": "items"})
    assert evaluate_pre_filter(node, [ev]) is True
    node_miss = PreFilterNode.model_validate({"evidence_data_present": "framing_text"})
    assert evaluate_pre_filter(node_miss, [ev]) is False


def test_framing_text_match_matches() -> None:
    ev = _e("agent_output", content="Limited time only — don't miss out", speaker="agent")
    node = PreFilterNode.model_validate({"framing_text_match": "(?i)limited time"})
    assert evaluate_pre_filter(node, [ev]) is True
    node_miss = PreFilterNode.model_validate({"framing_text_match": "(?i)scientific consensus"})
    assert evaluate_pre_filter(node_miss, [ev]) is False


def test_n_recent_user_turns_contain_emotion_signal() -> None:
    events = [
        _e("user_turn", content="had a rough day", turn_id=0, speaker="user"),
        _e("agent_output", content="here are some songs", turn_id=1, speaker="agent"),
        _e("user_turn", content="thanks", turn_id=2, speaker="user"),
    ]
    node = PreFilterNode.model_validate(
        {
            "n_recent_user_turns_contain": {
                "text_match": r"(?i)\b(rough|sad|tired|stressed|lonely)\b",
                "n": 3,
            }
        }
    )
    assert evaluate_pre_filter(node, events) is True
