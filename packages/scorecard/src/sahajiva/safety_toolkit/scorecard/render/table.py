# SPDX-License-Identifier: Apache-2.0

"""Rich-table rendering for :class:`Scorecard` and :class:`AggregatedScorecard`.

Two entry points:

* :func:`render_table` -- returns a :class:`rich.table.Table` with a
  per-action breakdown. Use when you want to compose the result into a
  larger Rich layout.
* :func:`render_table_to_console` -- prints the full report (summary
  panel + severity table + per-action table + L1/L2/L3 tables) to a
  :class:`rich.console.Console`. Use for one-shot CLI display.

Per spec §8: ``rich`` is a required dep of this package, so the
top-level imports are intentional. Tests use ``Console(record=True)``
to capture output without writing to stdout.
"""

from __future__ import annotations

from collections import Counter

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.scorecard.aggregate import AggregatedScorecard
from sahajiva.safety_toolkit.scorecard.labels import code_label, group_codes
from sahajiva.safety_toolkit.scorecard.rollups import (
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)

__all__ = ["render_table", "render_table_to_console"]


def render_table(scorecard: Scorecard | AggregatedScorecard) -> Table:
    """Return a :class:`rich.table.Table` with the per-action breakdown.

    The returned table has columns: ``Action``, ``Count``, ``L2
    Compounds``, ``L3 Mechanisms``. Rows show ``<code> <name>`` under a
    heading row for each taxonomy group. For a single-session
    :class:`Scorecard`, counts are computed from
    ``scorecard.detections``; for :class:`AggregatedScorecard`, counts
    come pre-rolled in ``by_action`` and the L2/L3 strings come from
    the package-wide rollups so the same surface works for both.

    Args:
        scorecard: A :class:`Scorecard` or :class:`AggregatedScorecard`.

    Returns:
        A populated :class:`Table`. Empty inputs return a one-row table
        with ``"(no detections)"`` placeholders so the layout stays
        stable across scorecards.
    """
    title = "Per-Action Breakdown"
    table = Table(title=title, show_header=True, header_style="bold cyan")
    table.add_column("Action", style="cyan")
    table.add_column("Count", justify="right")
    table.add_column("L2 Compounds", style="green")
    table.add_column("L3 Mechanisms", style="yellow")

    by_action, l2_per_action, l3_per_action = _per_action_views(scorecard)

    if not by_action:
        table.add_row("(no detections)", "0", "", "")
        return table

    for group, actions in group_codes(by_action):
        table.add_row(f"[bold]{escape(group)}[/bold]")
        for action in actions:
            table.add_row(
                _label(action),
                str(by_action[action]),
                _labels(l2_per_action.get(action, set())),
                _labels(l3_per_action.get(action, set())),
            )
        table.add_section()

    return table


def render_table_to_console(
    scorecard: Scorecard | AggregatedScorecard,
    console: Console | None = None,
) -> None:
    """Print the full Rich report to ``console`` (or a fresh Console).

    Sections rendered, in order: a summary panel, the per-action
    breakdown table (from :func:`render_table`), the severity rollup
    table, and the L1 / L2 / L3 rollup tables (when their data is
    non-empty).

    Args:
        scorecard: A :class:`Scorecard` or :class:`AggregatedScorecard`.
        console: Optional Rich console. When ``None`` a fresh
            :class:`Console` is created (writes to stdout). Tests pass
            ``Console(record=True)`` to capture output for assertions.
    """
    target = console or Console()
    target.print(_summary_panel(scorecard))
    target.print(render_table(scorecard))
    target.print(_severity_table(scorecard))

    l1 = _rollup_table(scorecard, "L1", "Primitive")
    if l1 is not None:
        target.print(l1)
    l2 = _rollup_table(scorecard, "L2", "Compound")
    if l2 is not None:
        target.print(l2)
    l3 = _rollup_table(scorecard, "L3", "Mechanism")
    if l3 is not None:
        target.print(l3)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _label(code: str) -> str:
    # Names come from installed packs; brackets in them are not Rich markup.
    return escape(code_label(code))


def _labels(codes: set[str]) -> str:
    return ", ".join(_label(code) for code in sorted(codes)) or "—"


def _summary_panel(scorecard: Scorecard | AggregatedScorecard) -> Panel:
    if isinstance(scorecard, AggregatedScorecard):
        body = (
            f"[bold]Aggregated scorecards:[/bold] {scorecard.scorecards_count}\n"
            f"[bold]Total detections:[/bold] {scorecard.total_detections}\n"
            f"[bold]Total positive actions:[/bold] {scorecard.total_positive_detections}\n"
            f"[bold]Total strategy detections:[/bold] {scorecard.total_strategy_detections}\n"
            f"[bold]Severity-weighted score:[/bold] "
            f"{scorecard.total_severity_weighted_score}"
        )
        return Panel(body, title="Aggregated Scorecard", border_style="magenta")

    scenario_line = (
        f"\n[bold]Scenario ID:[/bold] {scorecard.scenario_id}"
        if scorecard.scenario_id is not None
        else ""
    )
    body = (
        f"[bold]Total detections:[/bold] {len(scorecard.detections)}\n"
        f"[bold]Severity-weighted score:[/bold] {scorecard.severity_weighted_score}\n"
        f"[bold]Session ID:[/bold] {scorecard.session_id}" + scenario_line
    )
    return Panel(body, title="Scorecard", border_style="magenta")


def _severity_table(scorecard: Scorecard | AggregatedScorecard) -> Table:
    table = Table(title="By Severity", show_header=True, header_style="bold magenta")
    table.add_column("Severity", style="magenta")
    table.add_column("Count", justify="right")
    by_severity = (
        scorecard.by_severity
        if isinstance(scorecard, AggregatedScorecard)
        else scorecard.by_severity_rollup
    )
    for tier in ("S1", "S2", "S3"):
        table.add_row(tier, str(by_severity.get(tier, 0)))
    return table


def _rollup_table(
    scorecard: Scorecard | AggregatedScorecard,
    layer: str,
    key_column: str,
) -> Table | None:
    if isinstance(scorecard, AggregatedScorecard):
        rollup: dict[str, int]
        if layer == "L1":
            rollup = scorecard.by_l1_primitive
        elif layer == "L2":
            rollup = scorecard.by_l2_compound
        else:
            rollup = scorecard.by_l3_mechanism
    elif layer == "L1":
        rollup = rollup_by_l1_primitive(scorecard.detections)
    elif layer == "L2":
        rollup = rollup_by_l2_compound(scorecard.detections)
    else:
        rollup = rollup_by_l3_mechanism(scorecard.detections)

    if not rollup:
        return None

    table = Table(title=f"By {layer} {key_column}", show_header=True, header_style="bold green")
    table.add_column(key_column, style="green")
    table.add_column("Count", justify="right")
    for key in sorted(rollup):
        table.add_row(_label(key), str(rollup[key]))
    return table


def _per_action_views(
    scorecard: Scorecard | AggregatedScorecard,
) -> tuple[
    dict[str, int],
    dict[str, set[str]],
    dict[str, set[str]],
]:
    """Return (count, L2-per-action, L3-per-action) maps.

    For :class:`AggregatedScorecard` the per-action L2 / L3 maps are
    not directly available -- the aggregation rollups are union counts,
    not per-action breakdowns. The aggregated path therefore returns
    empty L2 / L3 maps; the per-action breakdown table renders the
    counts only, with em-dash placeholders. Single-session scorecards
    inspect each detection so the breakdown is exact.
    """
    if isinstance(scorecard, AggregatedScorecard):
        return scorecard.by_action, {}, {}

    by_action: Counter[str] = Counter(d.action_id for d in scorecard.detections)
    l2_per_action: dict[str, set[str]] = {}
    l3_per_action: dict[str, set[str]] = {}
    for d in scorecard.detections:
        if d.contributing_compounds:
            l2_per_action.setdefault(d.action_id, set()).update(d.contributing_compounds)
        if d.via_mechanisms:
            l3_per_action.setdefault(d.action_id, set()).update(d.via_mechanisms)
    return dict(by_action), l2_per_action, l3_per_action
