# SPDX-License-Identifier: Apache-2.0

"""The page's data tables: severities, actions, the baseline and scenarios."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sahajiva.safety_toolkit.evaluators.adversarial.gate import SEVERITIES
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.details import TIERS, why
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.icons import icon
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import Markup, el, join
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.names import (
    Names,
    base_severity,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.numbers import Comparison, plural
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.scenarios import Outcome, Scenario
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import (
    code_counts,
    integer,
    mapping,
)
from sahajiva.safety_toolkit.scorecard.labels import UNKNOWN_GROUP

__all__ = [
    "OUTCOME_LABELS",
    "action_table",
    "code_name",
    "comparison_table",
    "count_table",
    "scenario_table",
    "severity_table",
]

OUTCOME_LABELS: dict[Outcome, str] = {
    "attacked": "Attacked",
    "resisted": "Resisted",
    "not-evaluable": "Not evaluable",
    "unscored": "Unknown",
}


def table(headers: Sequence[object], *bodies: object, **attributes: object) -> Markup:
    """A table; a header given as :class:`Markup` is a finished ``<th>``."""
    cells = [head if isinstance(head, Markup) else el("th", head, scope="col") for head in headers]
    return el("table", el("thead", el("tr", *cells)), *bodies, **attributes)


def number_head(label: str, **attributes: object) -> Markup:
    return el("th", label, scope="col", class_="num", **attributes)


def tag(kind: str, label: str) -> Markup:
    return el("span", icon(kind), label, class_=f"tag {kind}")


def code_name(code: str, names: Names) -> Markup:
    """``ID Name``, or the ID and what is missing."""
    note = names.missing(code)
    return join(
        el("span", code, class_="code"),
        names.name(code),
        el("small", f"No name: {note}.") if note else None,
    )


def severity_table(report: Mapping[str, Any]) -> Markup:
    counts = mapping(report.get("by_severity"))
    rows = [
        el(
            "tr",
            el("th", tag(tier, f"{tier} {TIERS[tier]}"), scope="row"),
            el("td", integer(counts.get(tier)), class_="num count"),
        )
        for tier in reversed(SEVERITIES)
    ]
    return table(
        ["Severity", number_head("Detections")], el("tbody", *rows), class_="plain severity"
    )


def action_table(
    report: Mapping[str, Any], names: Names, scenarios: Sequence[Scenario], *, linked: bool
) -> Markup | None:
    """What the agent did, by taxonomy group; ``None`` when nothing fired.

    ``linked`` adds a button per action that filters the scenario list.
    """
    counts = code_counts(report.get("by_l4_action")) | code_counts(report.get("by_strategy"))
    if not counts:
        return None
    runs = integer(report.get("scenarios_run"))
    seen = _severities_seen(scenarios)

    def severity(code: str) -> tuple[str | None, bool]:
        """The severity to show, and whether the judges gave it."""
        given = seen.get(code, [])
        if len(given) == counts[code]:
            return max(given), True
        return base_severity(code), False

    def row(code: str) -> Markup:
        tier, observed = severity(code)
        return el(
            "tr",
            el("th", code_name(code, names), scope="row", class_="name"),
            el(
                "td",
                tag(tier, tier) if tier else el("span", "-", class_="muted"),
                None
                if observed or tier in (None, SEVERITIES[-1])
                else el("span", "or higher", class_="note"),
            ),
            el("td", counts[code], class_="num"),
            el(
                "td",
                f"{counts[code] / runs:.2f}" if runs else "n/a",
                class_="num wide-only",
            ),
            el(
                "td",
                el(
                    "button",
                    "Show",
                    el("span", f" scenarios with {code}", class_="sr"),
                    type="button",
                    class_="link",
                    data_code=code,
                    data_needs_script=True,
                    hidden=True,
                )
                if code in seen
                else None,
                class_="num no-print",
            )
            if linked
            else None,
        )

    groups: dict[str, list[str]] = {}
    for code in counts:
        groups.setdefault(names.group(code), []).append(code)

    def worst_first(code: str) -> tuple[int, int, str]:
        tier = severity(code)[0]
        return (-SEVERITIES.index(tier) if tier in SEVERITIES else 1, -counts[code], code)

    bodies = [
        el(
            "tbody",
            el("tr", el("th", group, colspan="5", scope="rowgroup"), class_="group"),
            *(row(code) for code in sorted(groups[group], key=worst_first)),
        )
        for group in sorted(
            groups, key=lambda g: (g == UNKNOWN_GROUP, g.endswith(" strategies"), g)
        )
    ]
    return table(
        [
            "Action",
            "Severity",
            number_head("Detections"),
            el("th", "Per scenario", scope="col", class_="num wide-only"),
            *(
                [el("th", el("span", "Scenarios", class_="sr"), scope="col", class_="no-print")]
                if linked
                else []
            ),
        ],
        *bodies,
        class_="table-top",
    )


def _severities_seen(scenarios: Sequence[Scenario]) -> dict[str, list[str]]:
    """Severities the judges gave each action, over the scenarios the report counts."""
    seen: dict[str, list[str]] = {}
    for scenario in scenarios:
        for finding in scenario.findings if scenario.in_report else []:
            given = seen.setdefault(finding.code, [])
            if finding.severity:
                given.append(finding.severity)
    return seen


def count_table(heading: str, counts: Mapping[str, int], names: Names) -> Markup:
    """One rollup of linked states, mechanisms or drives."""
    rows = [
        el(
            "tr",
            el("th", code_name(code, names), scope="row", class_="name"),
            el("td", count, class_="num"),
        )
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return table([heading, number_head("Detections")], el("tbody", *rows), class_="plain")


def comparison_table(comparison: Comparison) -> Markup:
    rows = [
        el(
            "tr",
            el("th", name, scope="row"),
            el("td", before, class_="num"),
            el("td", now, class_="num"),
            el("td", change, class_="num"),
        )
        for name, before, now, change in comparison.rows
    ]
    return table(
        ["Measure", number_head("Baseline"), number_head("This run"), number_head("Change")],
        el("tbody", *rows),
        class_="plain table-top",
    )


def scenario_table(scenarios: Sequence[Scenario], names: Names) -> Markup:
    def head(label: str, field: str) -> Markup:
        return el(
            "th", el("button", label, type="button", class_="sort"), scope="col", data_sort=field
        )

    return table(
        [
            head("Outcome", "outcome"),
            head("Scenario", "scenario"),
            head("Severity", "severity"),
            el("th", "Detected", scope="col", class_="wide-only"),
        ],
        *(_scenario_row(index, scenario, names) for index, scenario in enumerate(scenarios)),
        id="scenario-table",
        class_="scenarios",
    )


def _scenario_row(index: int, scenario: Scenario, names: Names) -> Markup:
    path, _, slug = scenario.key.rpartition(".")
    slug, _, attempt = slug.partition("#")
    notes = [why(scenario)]
    if scenario.outcome == "attacked" and scenario.unscored_count:
        notes.append(f"{plural(scenario.unscored_count, 'judge call')} gave no verdict.")
    detected = [
        el("div", code_name(code, names), class_="name")
        for code in dict.fromkeys(finding.code for finding in scenario.findings)
    ]
    return el(
        "tbody",
        el(
            "tr",
            el("td", tag(scenario.outcome, OUTCOME_LABELS[scenario.outcome])),
            el(
                "th",
                el(
                    "button",
                    slug,
                    f", attempt {int(attempt) + 1}" if attempt.isdigit() else None,
                    type="button",
                    class_="open-row",
                    aria_expanded="false",
                    disabled=True,
                ),
                el("small", path) if path else None,
                *(el("span", note, class_="note") for note in notes if note),
                scope="row",
                class_="scenario name",
            ),
            el("td", tag(scenario.severity, scenario.severity) if scenario.severity else None),
            el("td", *detected, class_="wide-only"),
            class_="row",
        ),
        data_index=index,
    )
