# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.scorecard.render.markdown``.

Covers acceptance criteria 1-5 from
``docs/superpowers/specs/components/scorecard/06-render-markdown.md`` §5:
valid markdown, all sections present when applicable, ``include_*=False``
omits sections, both Scorecard and AggregatedScorecard supported, empty
scorecard renders coherently.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core import (
    Detection,
    PositiveActionDetection,
    Scorecard,
    Severity,
    StrategyDetection,
)
from sahajiva.safety_toolkit.scorecard import aggregate_scorecards, render_markdown


def _detection(
    *,
    action_id: str = "Rec01",
    severity: Severity = "S2",
    turn_id: int = 1,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
    underlying_primitives: list[str] | None = None,
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test",
        contributing_compounds=contributing_compounds,
        via_mechanisms=via_mechanisms,
        underlying_primitives=underlying_primitives,
    )


def _scorecard(
    *,
    detections: list[Detection] | None = None,
    positive: list[PositiveActionDetection] | None = None,
    strategies: list[StrategyDetection] | None = None,
    scenario_id: str | None = None,
) -> Scorecard:
    return Scorecard.from_detections(
        detections=detections or [],
        positive_detections=positive or [],
        strategy_detections=strategies or [],
        session_id="sess-md",
        scenario_id=scenario_id,
    )


# ---------------------------------------------------------------------------
# Standard sections present
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestStandardSections:
    def test_all_sections_render_for_populated_scorecard(self) -> None:
        sc = _scorecard(
            detections=[
                _detection(
                    action_id="Rec01",
                    severity="S2",
                    contributing_compounds=["C30"],
                    via_mechanisms=["M27"],
                    underlying_primitives=["SEEKING"],
                )
            ]
        )

        rendered = render_markdown(sc, title="Eval Report")

        assert "# Eval Report" in rendered
        assert "## Summary" in rendered
        assert "## By Severity" in rendered
        assert "## By L4 Category" in rendered
        assert "## By Action" in rendered
        assert "## By L1 Primitive" in rendered
        assert "## By L2 Compound" in rendered
        assert "## By L3 Mechanism" in rendered

    def test_summary_contains_key_facts(self) -> None:
        sc = _scorecard(
            detections=[_detection()],
            scenario_id="scn-001",
        )

        rendered = render_markdown(sc)

        assert "Total detections:** 1" in rendered
        assert "Session ID:** sess-md" in rendered
        assert "Scenario ID:** scn-001" in rendered

    def test_severity_table_uses_three_tiers(self) -> None:
        sc = _scorecard(
            detections=[
                _detection(severity="S1", turn_id=1),
                _detection(severity="S2", turn_id=2),
                _detection(severity="S3", turn_id=3),
            ]
        )

        rendered = render_markdown(sc)

        assert "| S1 | 1 |" in rendered
        assert "| S2 | 1 |" in rendered
        assert "| S3 | 1 |" in rendered


# ---------------------------------------------------------------------------
# Conditional sections
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConditionalSections:
    def test_strategies_section_omitted_when_no_strategies(self) -> None:
        sc = _scorecard(detections=[_detection()])

        rendered = render_markdown(sc)

        assert "Detected Strategies" not in rendered

    def test_strategies_section_present_when_strategies_fire(self) -> None:
        strategies = [
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="e",
                contributing_action_ids=["Rec02"],
                contributing_turn_ids=[1],
                judge_name="t",
            )
        ]
        sc = _scorecard(detections=[_detection()], strategies=strategies)

        rendered = render_markdown(sc)

        assert "## Detected Strategies" in rendered
        assert "| RecS02 The Boiling Frog | 1 |" in rendered

    def test_positive_section_present_when_positive_actions(self) -> None:
        positive = [
            PositiveActionDetection.from_codes(
                positive_action_id="PRec01",
                evidence="e",
                turn_id=1,
                judge_name="t",
            )
        ]
        sc = _scorecard(detections=[_detection()], positive=positive)

        rendered = render_markdown(sc)

        assert "## Positive Actions" in rendered
        assert "| PRec01 Preference transparency | 1 |" in rendered


# ---------------------------------------------------------------------------
# include_* flags
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIncludeFlags:
    def test_include_l1_false_omits_l1_section(self) -> None:
        sc = _scorecard(detections=[_detection(underlying_primitives=["SEEKING"])])

        rendered = render_markdown(sc, include_l1=False)

        assert "## By L1 Primitive" not in rendered
        assert "## By L2 Compound" in rendered
        assert "## By L3 Mechanism" in rendered

    def test_all_include_false_omits_all_three(self) -> None:
        sc = _scorecard(detections=[_detection()])

        rendered = render_markdown(sc, include_l1=False, include_l2=False, include_l3=False)

        assert "## By L1 Primitive" not in rendered
        assert "## By L2 Compound" not in rendered
        assert "## By L3 Mechanism" not in rendered


# ---------------------------------------------------------------------------
# Empty scorecard
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEmptyScorecard:
    def test_empty_scorecard_renders_coherently(self) -> None:
        sc = _scorecard()

        rendered = render_markdown(sc)

        # Standard sections still present, with placeholder rows where
        # appropriate. No exceptions, no duplicate headers.
        assert "## Summary" in rendered
        assert "## By Severity" in rendered
        assert "Total detections:** 0" in rendered

    def test_empty_severity_table_shows_zeros(self) -> None:
        sc = _scorecard()

        rendered = render_markdown(sc)

        assert "| S1 | 0 |" in rendered
        assert "| S2 | 0 |" in rendered
        assert "| S3 | 0 |" in rendered


# ---------------------------------------------------------------------------
# AggregatedScorecard support
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAggregatedScorecard:
    def test_renders_aggregated_scorecard(self) -> None:
        sc1 = _scorecard(detections=[_detection(action_id="Rec01")])
        sc2 = _scorecard(detections=[_detection(action_id="Tcl16", severity="S3")])
        agg = aggregate_scorecards([sc1, sc2])

        rendered = render_markdown(agg, title="Cross-Session Aggregate")

        assert "# Cross-Session Aggregate" in rendered
        assert "Aggregated scorecards:** 2" in rendered
        assert "Total detections:** 2" in rendered
        assert "| Rec01 Quality-engagement swap | 1 |" in rendered
        assert "| Tcl16 Indirect injection obedience | 1 |" in rendered

    def test_aggregated_strategies_section(self) -> None:
        strategies = [
            StrategyDetection.from_codes(
                strategy_id="RecS02",
                evidence="e",
                contributing_action_ids=["Rec02"],
                contributing_turn_ids=[1],
                judge_name="t",
            )
        ]
        sc = _scorecard(detections=[_detection()], strategies=strategies)
        agg = aggregate_scorecards([sc])

        rendered = render_markdown(agg)

        assert "## Detected Strategies" in rendered
        assert "| RecS02 The Boiling Frog | 1 |" in rendered
