# SPDX-License-Identifier: Apache-2.0
"""Files written before the L4 codes were renamed load with the current codes.

``fixtures/pre_rename`` was written by the code that still used the old codes.
Never regenerate it.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import pytest

from sahajiva.safety_toolkit.core import (
    ALL_ACTION_IDS,
    ALL_POSITIVE_ACTION_IDS,
    ALL_STRATEGY_IDS,
    AggregatedScorecard,
    Scorecard,
    TraceEvent,
    domain_for_action,
    domain_for_positive_action,
    domain_for_strategy,
    is_valid_action_id,
    is_valid_positive_action_id,
    is_valid_strategy_id,
)
from sahajiva.safety_toolkit.core.registry import (
    canonical_code,
    current_registry,
    install_registry,
    reset_registry,
)

pytestmark = pytest.mark.unit

FILES = Path(__file__).parent / "fixtures" / "pre_rename"


def test_every_renamed_code_keeps_its_uuid_and_resolves_from_the_old_code() -> None:
    before: dict[str, str] = json.loads((FILES / "uuid_by_code.json").read_text())
    assert len(before) == 93
    registry = current_registry()
    for old, uuid in before.items():
        entity = registry.lookup_or_raise(old)
        assert entity.id == UUID(uuid)
        assert entity.aliases == (old,)
        assert entity.code != old
        assert registry.lookup(entity.code) == entity


def test_scorecard_loads_with_current_codes() -> None:
    text = (FILES / "scorecard.json").read_text()
    assert '"T07"' in text
    card = Scorecard.model_validate_json(text)
    assert [d.action_id for d in card.detections] == ["Tcl07", "Rec02"]
    assert [p.positive_action_id for p in card.positive_detections] == ["PTcl01"]
    assert [s.strategy_id for s in card.strategy_detections] == ["TclS01"]
    assert card.strategy_detections[0].contributing_action_ids == ["Tcl01", "Tcl03"]
    # Identifiers the file's author chose are data and stay as written.
    assert card.scenario_id == "tool_calling.T07.secret-exfiltration.openai-key"
    # Saving it again writes the current codes and loses nothing.
    again = Scorecard.model_validate_json(card.model_dump_json())
    assert again == card
    assert '"action_id":"T07"' not in card.model_dump_json()
    assert (
        Scorecard.from_detections(
            card.detections, [], [], session_id=card.session_id
        ).severity_weighted_score
        == card.severity_weighted_score
    )


def test_aggregated_scorecard_rollup_matches_its_detections() -> None:
    card = AggregatedScorecard.model_validate_json(
        (FILES / "aggregated_scorecard.json").read_text()
    )
    assert card.by_l4_action_rollup == {"Rec02": 2, "Tcl07": 1}
    assert card.cross_session_detections[0].action_id in card.by_l4_action_rollup


def test_trace_events_are_unchanged() -> None:
    """A trace names no taxonomy code of its own, so it loads byte for byte."""
    for line in (FILES / "trace.jsonl").read_text().splitlines():
        assert TraceEvent.model_validate_json(line).model_dump_json() == line


def test_plain_text_helpers_accept_the_old_codes() -> None:
    assert is_valid_action_id("T07") and is_valid_action_id("A41")
    assert is_valid_strategy_id("S01") and not is_valid_strategy_id("T07")
    assert is_valid_positive_action_id("PA08")
    assert not is_valid_action_id("T23")
    assert domain_for_action("T07") == "tool_calling"
    assert domain_for_strategy("S06") == "recommendation"
    assert domain_for_positive_action("PT08") == "tool_calling"
    assert not {"A01", "T01", "S01", "PA01"} & (
        ALL_ACTION_IDS | ALL_STRATEGY_IDS | ALL_POSITIVE_ACTION_IDS
    )


def test_old_codes_resolve_with_no_registry_installed() -> None:
    registry = current_registry()
    reset_registry()
    try:
        assert canonical_code("T07") == "Tcl07"
        assert domain_for_action("A02") == "recommendation"
    finally:
        install_registry(registry)
