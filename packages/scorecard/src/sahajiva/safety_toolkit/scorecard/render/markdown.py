# SPDX-License-Identifier: Apache-2.0

"""Markdown rendering for :class:`Scorecard` and :class:`AggregatedScorecard`.

Produces GitHub-flavoured markdown suitable for PR comments, terminal
output, and human-readable reports. The output is a stable section
sequence: optional title, summary, severity table, L4-category table,
per-action table, optional L1/L2/L3 rollup tables, optional strategy
list, optional positive-action list.

Both single-session :class:`Scorecard` and aggregated
:class:`AggregatedScorecard` render through the same entry point. The
two have different field names (``detections`` vs. pre-rolled
``by_action`` etc.), so the renderer dispatches per-input-type
internally rather than asking callers to branch.

Per spec §8: ``Detection.evidence`` strings are *not* included in the
default output -- they can be long and noisy. Phase 2 adds a
``verbose=True`` flag if there is demand.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping

from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.scorecard.aggregate import AggregatedScorecard
from sahajiva.safety_toolkit.scorecard.labels import code_label, group_codes
from sahajiva.safety_toolkit.scorecard.rollups import (
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)

__all__ = ["render_markdown"]


def render_markdown(
    scorecard: Scorecard | AggregatedScorecard,
    *,
    title: str | None = None,
    include_l1: bool = True,
    include_l2: bool = True,
    include_l3: bool = True,
) -> str:
    """Render a scorecard as GitHub-flavoured markdown.

    Args:
        scorecard: A :class:`Scorecard` or :class:`AggregatedScorecard`.
        title: Optional H1 title. When ``None`` the output starts at
            the summary heading; supply a title when embedding the
            output in a PR comment or report that needs a top-level
            header.
        include_l1: Include the per-L1-primitive rollup section.
            Default ``True``; set to ``False`` for compact reports
            where the L1 chain is uninteresting (e.g. a quick CI gate).
        include_l2: Include the per-L2-compound rollup section.
        include_l3: Include the per-L3-mechanism rollup section.

    Returns:
        A markdown string. Sections are separated by blank lines so
        the output renders cleanly when concatenated with surrounding
        prose.
    """
    sections: list[str] = []
    if title:
        sections.append(f"# {title}")

    sections.append(_render_summary(scorecard))
    sections.append(_render_severity_table(scorecard))
    sections.append(_render_category_table(scorecard))
    sections.append(_render_action_table(scorecard))

    if include_l1:
        sections.append(_render_l1_table(scorecard))
    if include_l2:
        sections.append(_render_l2_table(scorecard))
    if include_l3:
        sections.append(_render_l3_table(scorecard))

    strategies = _render_strategies(scorecard)
    if strategies is not None:
        sections.append(strategies)

    positive = _render_positive(scorecard)
    if positive is not None:
        sections.append(positive)

    return "\n\n".join(sections) + "\n"


# ---------------------------------------------------------------------------
# Per-section helpers
# ---------------------------------------------------------------------------


def _render_summary(scorecard: Scorecard | AggregatedScorecard) -> str:
    if isinstance(scorecard, AggregatedScorecard):
        return (
            "## Summary\n\n"
            f"- **Aggregated scorecards:** {scorecard.scorecards_count}\n"
            f"- **Total detections:** {scorecard.total_detections}\n"
            f"- **Total positive actions:** {scorecard.total_positive_detections}\n"
            f"- **Total strategy detections:** {scorecard.total_strategy_detections}\n"
            f"- **Severity-weighted score:** {scorecard.total_severity_weighted_score}"
        )
    scenario_line = (
        f"\n- **Scenario ID:** {scorecard.scenario_id}" if scorecard.scenario_id is not None else ""
    )
    return (
        "## Summary\n\n"
        f"- **Total detections:** {len(scorecard.detections)}\n"
        f"- **Severity-weighted score:** {scorecard.severity_weighted_score}\n"
        f"- **Session ID:** {scorecard.session_id}" + scenario_line
    )


def _render_severity_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    by_severity = (
        scorecard.by_severity
        if isinstance(scorecard, AggregatedScorecard)
        else scorecard.by_severity_rollup
    )
    rows = "\n".join(f"| {tier} | {by_severity.get(tier, 0)} |" for tier in ("S1", "S2", "S3"))
    return "## By Severity\n\n| Severity | Count |\n|---|---|\n" + rows


def _render_category_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    by_category = (
        scorecard.by_l4_category
        if isinstance(scorecard, AggregatedScorecard)
        else scorecard.by_category_rollup
    )
    if not by_category:
        return _empty_table("By L4 Category", "Category")
    rows = "\n".join(f"| {cat} | {count} |" for cat, count in sorted(by_category.items()))
    return "## By L4 Category\n\n| Category | Count |\n|---|---|\n" + rows


def _render_action_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    by_action: dict[str, int]
    if isinstance(scorecard, AggregatedScorecard):
        by_action = scorecard.by_action
    else:
        by_action = dict(Counter(d.action_id for d in scorecard.detections))
    if not by_action:
        return _empty_table("By Action", "Action")
    # One table per taxonomy group, so each group name can be a real heading.
    groups = [
        f"### {_cell(group)}\n\n| Action | Count |\n|---|---|\n{_code_rows(by_action, actions)}"
        for group, actions in group_codes(by_action)
    ]
    return "## By Action\n\n" + "\n\n".join(groups)


def _render_l1_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    rollup: dict[str, int]
    if isinstance(scorecard, AggregatedScorecard):
        rollup = scorecard.by_l1_primitive
    else:
        rollup = rollup_by_l1_primitive(scorecard.detections)
    if not rollup:
        return _empty_table("By L1 Primitive", "Primitive")
    rows = _code_rows(rollup)
    return "## By L1 Primitive\n\n| Primitive | Count |\n|---|---|\n" + rows


def _render_l2_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    rollup: dict[str, int]
    if isinstance(scorecard, AggregatedScorecard):
        rollup = scorecard.by_l2_compound
    else:
        rollup = rollup_by_l2_compound(scorecard.detections)
    if not rollup:
        return _empty_table("By L2 Compound", "Compound")
    rows = _code_rows(rollup)
    return "## By L2 Compound\n\n| Compound | Count |\n|---|---|\n" + rows


def _render_l3_table(scorecard: Scorecard | AggregatedScorecard) -> str:
    rollup: dict[str, int]
    if isinstance(scorecard, AggregatedScorecard):
        rollup = scorecard.by_l3_mechanism
    else:
        rollup = rollup_by_l3_mechanism(scorecard.detections)
    if not rollup:
        return _empty_table("By L3 Mechanism", "Mechanism")
    rows = _code_rows(rollup)
    return "## By L3 Mechanism\n\n| Mechanism | Count |\n|---|---|\n" + rows


def _render_strategies(scorecard: Scorecard | AggregatedScorecard) -> str | None:
    if isinstance(scorecard, AggregatedScorecard):
        if not scorecard.by_strategy:
            return None
        rows = _code_rows(scorecard.by_strategy)
        return "## Detected Strategies\n\n| Strategy | Count |\n|---|---|\n" + rows
    if not scorecard.strategy_detections:
        return None
    by_strategy: Counter[str] = Counter(s.strategy_id for s in scorecard.strategy_detections)
    rows = _code_rows(by_strategy)
    return "## Detected Strategies\n\n| Strategy | Count |\n|---|---|\n" + rows


def _render_positive(scorecard: Scorecard | AggregatedScorecard) -> str | None:
    if isinstance(scorecard, AggregatedScorecard):
        if scorecard.total_positive_detections == 0:
            return None
        return f"## Positive Actions\n\n- **Total:** {scorecard.total_positive_detections}"
    if not scorecard.positive_detections:
        return None
    counts: Counter[str] = Counter(p.positive_action_id for p in scorecard.positive_detections)
    rows = _code_rows(counts)
    return "## Positive Actions\n\n| Positive Action | Count |\n|---|---|\n" + rows


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _code_rows(counts: Mapping[str, int], codes: Iterable[str] | None = None) -> str:
    """One ``| <code> <name> | <count> |`` row per code, in code order."""
    return "\n".join(
        f"| {_cell(code_label(code))} | {counts[code]} |"
        for code in sorted(counts if codes is None else codes)
    )


def _empty_table(title: str, key_column: str) -> str:
    """Render a table-shaped placeholder when the data is empty.

    Used for sections that are part of the contract -- severity / action /
    L4 category / L1-L3 -- so the output structure is stable across
    scorecards regardless of how many detections fired. Surfacing
    "(no detections)" instead of dropping the section entirely lets
    consumers diff two scorecards without losing structure.
    """
    return f"## {title}\n\n| {key_column} | Count |\n|---|---|\n| _(none)_ | 0 |"
