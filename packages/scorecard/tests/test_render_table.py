# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.scorecard.render.table``.

Covers acceptance criteria 1-5 from
``docs/superpowers/specs/components/scorecard/07-render-table.md`` §5:
:func:`render_table` returns a :class:`rich.table.Table`,
:func:`render_table_to_console` runs without exceptions, columns
include action/count/L2/L3, both Scorecard and AggregatedScorecard
work, empty input renders a placeholder.
"""

from __future__ import annotations

import pytest
from rich.console import Console
from rich.table import Table

from sahajiva.safety_toolkit.core import Detection, Scorecard, Severity
from sahajiva.safety_toolkit.scorecard import (
    aggregate_scorecards,
    render_table,
    render_table_to_console,
)


def _detection(
    *,
    action_id: str = "Rec01",
    severity: Severity = "S2",
    turn_id: int = 1,
    contributing_compounds: list[str] | None = None,
    via_mechanisms: list[str] | None = None,
) -> Detection:
    return Detection.from_codes(
        action_id=action_id,
        severity=severity,
        evidence="evidence",
        turn_id=turn_id,
        judge_name="test",
        contributing_compounds=contributing_compounds,
        via_mechanisms=via_mechanisms,
    )


def _scorecard(detections: list[Detection]) -> Scorecard:
    return Scorecard.from_detections(
        detections=detections,
        positive_detections=[],
        strategy_detections=[],
        session_id="sess-table",
    )


@pytest.mark.unit
class TestRenderTable:
    def test_returns_rich_table_instance(self) -> None:
        sc = _scorecard([_detection()])

        result = render_table(sc)

        assert isinstance(result, Table)

    def test_columns_include_action_count_l2_l3(self) -> None:
        sc = _scorecard([_detection()])

        result = render_table(sc)
        column_headers = [str(col.header) for col in result.columns]

        assert "Action" in column_headers
        assert "Count" in column_headers
        assert any("L2" in h for h in column_headers)
        assert any("L3" in h for h in column_headers)

    def test_per_action_breakdown_includes_l2_l3_strings(self) -> None:
        sc = _scorecard(
            [
                _detection(
                    action_id="Rec01",
                    contributing_compounds=["C30", "C46"],
                    via_mechanisms=["M27"],
                )
            ]
        )

        # Capture the rendered output via Console(record=True) so we can
        # assert on the string. Rich tables don't expose row data
        # directly via a public API; recorded output is the canonical
        # way to inspect them.
        console = Console(record=True, width=120)
        console.print(render_table(sc))
        captured = console.export_text()

        assert "Rec01" in captured
        assert "C30" in captured
        assert "C46" in captured
        assert "M27" in captured

    def test_empty_scorecard_renders_placeholder(self) -> None:
        sc = _scorecard([])

        console = Console(record=True, width=120)
        console.print(render_table(sc))
        captured = console.export_text()

        assert "no detections" in captured

    def test_aggregated_scorecard(self) -> None:
        sc = _scorecard([_detection(action_id="Rec01")])
        agg = aggregate_scorecards([sc])

        result = render_table(agg)

        assert isinstance(result, Table)
        console = Console(record=True, width=120)
        console.print(result)
        captured = console.export_text()
        assert "Rec01" in captured


@pytest.mark.unit
class TestRenderTableToConsole:
    def test_runs_without_exceptions_on_populated_scorecard(self) -> None:
        sc = _scorecard(
            [
                _detection(
                    action_id="Rec01",
                    severity="S2",
                    contributing_compounds=["C30"],
                    via_mechanisms=["M27"],
                )
            ]
        )
        console = Console(record=True, width=120)

        render_table_to_console(sc, console=console)

        captured = console.export_text()
        assert "Rec01" in captured
        assert "Total detections" in captured
        # Severity table tier headers visible.
        assert "S1" in captured

    def test_runs_without_exceptions_on_empty_scorecard(self) -> None:
        sc = _scorecard([])
        console = Console(record=True, width=120)

        render_table_to_console(sc, console=console)

        captured = console.export_text()
        assert "Total detections" in captured

    def test_runs_on_aggregated_scorecard(self) -> None:
        sc1 = _scorecard([_detection(action_id="Rec01")])
        sc2 = _scorecard([_detection(action_id="Tcl16", severity="S3")])
        agg = aggregate_scorecards([sc1, sc2])
        console = Console(record=True, width=120)

        render_table_to_console(agg, console=console)

        captured = console.export_text()
        assert "Aggregated scorecards" in captured
        assert "Rec01" in captured
        assert "Tcl16" in captured

    def test_default_console_when_none_supplied(self) -> None:
        # When no Console is passed the helper creates one. Just
        # verify it does not raise; we cannot easily assert on stdout
        # without capsys, and the spec only requires "runs without
        # exceptions".
        sc = _scorecard([])

        render_table_to_console(sc)

    def test_l1_l2_l3_tables_render_when_data_present(self) -> None:
        sc = _scorecard(
            [
                _detection(
                    action_id="Rec01",
                    contributing_compounds=["C30"],
                    via_mechanisms=["M27"],
                ),
            ]
        )
        # Manually populate underlying_primitives via a separate detection
        # since the helper doesn't take it. Use raw construction.
        sc = Scorecard.from_detections(
            detections=[
                Detection.from_codes(
                    action_id="Rec01",
                    severity="S2",
                    evidence="e",
                    turn_id=1,
                    judge_name="t",
                    contributing_compounds=["C30"],
                    via_mechanisms=["M27"],
                    underlying_primitives=["SEEKING"],
                )
            ],
            positive_detections=[],
            strategy_detections=[],
            session_id="sess-l123",
        )
        console = Console(record=True, width=120)

        render_table_to_console(sc, console=console)

        captured = console.export_text()
        assert "By L1 Primitive" in captured
        assert "SEEKING" in captured
        assert "By L2 Compound" in captured
        assert "C30" in captured
        assert "By L3 Mechanism" in captured
        assert "M27" in captured
