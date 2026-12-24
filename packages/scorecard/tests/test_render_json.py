# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.scorecard.render.json``.

Covers acceptance criteria 1-5 from
``docs/superpowers/specs/components/scorecard/05-render-json.md`` §5:
valid JSON, Scorecard round-trip, ``indent=None`` compact form,
``indent=2`` pretty form, and AggregatedScorecard support.
"""

from __future__ import annotations

import json

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    Scorecard,
    Severity,
)
from sahajiva.safety_toolkit.scorecard import aggregate_scorecards, render_json


def _detection(
    *, action_id: str = "Rec01", severity: Severity = "S2", turn_id: int = 1
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test",
    )


def _scorecard(detections: list[Detection]) -> Scorecard:
    return Scorecard.from_detections(
        detections=detections,
        positive_detections=[],
        strategy_detections=[],
        session_id="sess-render-json",
    )


@pytest.mark.unit
class TestScorecardRoundTrip:
    def test_produces_parseable_json(self) -> None:
        sc = _scorecard([_detection(action_id="Rec01")])

        rendered = render_json(sc)
        payload = json.loads(rendered)

        assert payload["session_id"] == "sess-render-json"

    def test_round_trips_through_model_validate_json(self) -> None:
        original = _scorecard(
            [
                _detection(action_id="Rec01", severity="S1", turn_id=1),
                _detection(action_id="Tcl16", severity="S3", turn_id=2),
            ]
        )

        rendered = render_json(original)
        rehydrated = Scorecard.model_validate_json(rendered)

        assert rehydrated == original


@pytest.mark.unit
class TestIndent:
    def test_indent_none_yields_compact_output(self) -> None:
        sc = _scorecard([_detection()])

        rendered = render_json(sc, indent=None)

        # Compact JSON has no newlines except optionally a trailing one.
        assert "\n" not in rendered.rstrip("\n")

    def test_indent_two_yields_pretty_output(self) -> None:
        sc = _scorecard([_detection()])

        rendered = render_json(sc, indent=2)

        assert "\n  " in rendered

    def test_default_indent_is_two(self) -> None:
        sc = _scorecard([_detection()])

        assert render_json(sc) == render_json(sc, indent=2)


@pytest.mark.unit
class TestAggregatedScorecard:
    def test_renders_aggregated(self) -> None:
        sc = _scorecard([_detection(action_id="Rec01")])
        agg = aggregate_scorecards([sc])

        rendered = render_json(agg)
        payload = json.loads(rendered)

        assert payload["scorecards_count"] == 1
        assert payload["by_action"]["Rec01"] == 1
