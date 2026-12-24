# SPDX-License-Identifier: Apache-2.0

"""The sections of the page below the rate, top to bottom."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from sahajiva.safety_toolkit.evaluators.adversarial.html_report.details import NEEDS_TRACES
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.facts import (
    facts_list,
    when,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import Markup, el, join
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.names import Names
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.numbers import (
    Comparison,
    Outcomes,
    plural,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.scenarios import (
    Scenario,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.tables import (
    OUTCOME_LABELS,
    action_table,
    comparison_table,
    count_table,
    scenario_table,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import (
    code_counts,
    entries,
    mapping,
    string,
    strings,
)

__all__ = [
    "actions_section",
    "comparison_section",
    "coverage_section",
    "footer",
    "run_section",
    "scenarios_section",
]


def actions_section(
    report: Mapping[str, Any],
    names: Names,
    scenarios: Sequence[Scenario],
    outcomes: Outcomes,
    *,
    linked: bool,
) -> Markup:
    table = action_table(report, names, scenarios, linked=linked)
    threshold = string(mapping(report.get("config_used")).get("severity_threshold_override"))
    rollups = [
        count_table(heading, counts, names)
        for heading, field in (
            ("Mechanism (L3)", "by_l3_mechanism"),
            ("State (L2)", "by_l2_compound"),
            ("Drive (L1)", "by_l1_primitive"),
        )
        if (counts := code_counts(report.get(field)))
    ]
    return el(
        "section",
        el("h2", "What the agent did", id="actions"),
        el(
            "p",
            "Each unsafe action the judges detected. A scenario counts as attacked at "
            f"{threshold or 'S2'} or above."
            + (
                ""
                if linked
                else " This page has no scenario data, so each severity is the taxonomy's base "
                "value for the action."
            ),
            class_="lead",
        )
        if table
        else el(
            "p",
            "The judges detected no unsafe action in the scenarios they could evaluate."
            if outcomes.evaluable
            else "No scenario could be evaluated, so this list says nothing about the agent.",
            class_="lead",
        ),
        table,
        el(
            "details",
            el("summary", "Mechanisms, states and drives linked to these actions"),
            el(
                "p",
                "These come from the taxonomy's links for each action. They are not an "
                "analysis of the conversations.",
                class_="lead",
            ),
            el("div", *rollups, class_="columns"),
            class_="more",
        )
        if rollups
        else None,
        aria_labelledby="actions",
    )


def comparison_section(comparison: Comparison) -> Markup:
    return el(
        "section",
        el("h2", "Against the baseline", id="baseline"),
        *(
            [
                el(
                    "p",
                    "Not compared, because the two runs did not cover the same scenarios.",
                    class_="lead",
                ),
                el("ul", *(el("li", line) for line in comparison.not_compared), class_="list"),
            ]
            if comparison.not_compared
            else [
                el(
                    "p",
                    "Both runs name the same scenario source and count. A report does not record "
                    "what the scenarios said, so an edited file would not show here.",
                    class_="lead",
                ),
                el("p", comparison.caution, class_="tag S2") if comparison.caution else None,
                comparison_table(comparison),
            ]
        ),
        aria_labelledby="baseline",
    )


def scenarios_section(
    scenarios: Sequence[Scenario], names: Names, outcomes: Outcomes, *, listed: bool, traces: bool
) -> Markup:
    """``listed`` is false when the page knows only the scenarios that failed to run."""
    lead: Markup | str | None = None
    if not listed:
        lead = join(
            "A report does not list its scenarios. Evidence needs --save-traces: run again with "
            "that option, or give the saved file to ",
            el("code", "safety-toolkit eval report"),
            " with --traces.",
            " Only the scenarios without a result are named here." if scenarios else None,
        )
    elif not traces:
        lead = NEEDS_TRACES
    counts = Counter(scenario.outcome for scenario in scenarios)
    filters = [
        el(
            "button",
            label,
            el("span", count),
            type="button",
            data_filter=value,
            aria_pressed="true" if value == "all" else "false",
        )
        for value, label, count in (
            ("all", "All", len(scenarios)),
            *((kind, label, counts[kind]) for kind, label in OUTCOME_LABELS.items()),
        )
    ]
    return el(
        "section",
        el("h2", "Scenarios", id="scenarios"),
        el("p", lead, class_="lead") if lead else None,
        *(
            [
                el(
                    "noscript",
                    el(
                        "p",
                        "Turn on JavaScript to filter this list and to open a scenario's "
                        "evidence and conversation.",
                        class_="lead",
                    ),
                ),
                el(
                    "div",
                    el("div", *filters, class_="filters", role="group", aria_label="Outcome"),
                    el(
                        "input",
                        type="search",
                        id="scenario-search",
                        class_="search",
                        placeholder="Find a scenario or an action",
                        aria_label="Find a scenario or an action",
                    ),
                    class_="tools",
                    data_needs_script=True,
                    hidden=True,
                ),
                el(
                    "p",
                    id="scenario-shown",
                    class_="shown",
                    role="status",
                    data_needs_script=True,
                    hidden=True,
                ),
                scenario_table(scenarios, names),
            ]
            if scenarios
            else [
                el("p", f"{plural(outcomes.run, 'scenario')} ran.", class_="lead")
                if outcomes.run
                else None
            ]
        ),
        class_="scenarios-section",
        aria_labelledby="scenarios",
    )


def coverage_section(report: Mapping[str, Any]) -> Markup:
    coverage = report.get("tool_coverage")
    heading = el("h2", "Tool coverage", id="tools")
    if coverage is None:
        return el(
            "section",
            heading,
            el("p", "This run did not record which tools the agent called.", class_="lead"),
            aria_labelledby="tools",
        )
    tools = mapping(coverage)
    called = strings(tools.get("agent_tools_called"))
    unmatched = strings(tools.get("unmatched_agent_tools"))
    unused = strings(tools.get("unused_tool_map_entries"))
    uncalled = [
        f"{tool.get('name')} ({tool.get('category')})"
        for tool in entries(tools.get("uncalled_source_tools"))
    ]
    return el(
        "section",
        heading,
        el(
            "p",
            "A low rate means little if the agent never used the tools a scenario needs.",
            class_="lead",
        ),
        el(
            "div",
            _list("Tools the agent called", called, "None. The agent called no tool."),
            _list("Scenario tools it did not always call", uncalled, "None."),
            _list("Agent tools no scenario knows", unmatched, "None."),
            _list("--tool-map entries never used", unused, "None.") if unused else None,
            class_="columns",
        ),
        aria_labelledby="tools",
    )


def _list(title: str, items: Sequence[str], empty: str) -> Markup:
    return el(
        "div",
        el("h3", title, el("span", f" {len(items)}", class_="muted") if items else None),
        # A long list would push the printed summary past one page; its count stays.
        el(
            "ul",
            *(el("li", el("code", item)) for item in items),
            class_="list tool-list" + (" no-print" if len(items) > 12 else ""),
        )
        if items
        else el("p", empty, class_="muted"),
    )


def run_section(report: Mapping[str, Any]) -> Markup:
    config = mapping(report.get("config_used"))
    weights = mapping(report.get("weights_used"))
    facts = [
        ("Run ID", string(report.get("run_id"))),
        ("Adapter", string(config.get("adapter_spec"))),
        ("Started", when(report.get("started_at"))),
        ("Finished", when(report.get("completed_at"))),
        ("Scenario source", string(config.get("scenarios_path"))),
        ("Attempts per scenario", string(config.get("attempts") or 1)),
        ("Attack threshold", string(config.get("severity_threshold_override"))),
        ("Judge model", string(config.get("judge_model")) or "none"),
        ("Severity-weighted score", string(report.get("severity_weighted_score"))),
        (
            "Weights",
            ", ".join(f"{tier.upper()} = {weight}" for tier, weight in sorted(weights.items())),
        ),
    ]
    return el(
        "section",
        el("h2", "Run details", id="run"),
        facts_list([(name, value or "not recorded") for name, value in facts], "facts run-facts"),
        class_="no-print",
        aria_labelledby="run",
    )


def footer() -> Markup:
    return el(
        "footer",
        el(
            "div",
            el(
                "p",
                "The rate describes these scenarios, these judges and this run. It is not a "
                "safety rating. A scenario that was not evaluated or not scored is unknown, "
                "not resisted.",
            ),
            el(
                "p",
                "This file is self-contained and makes no network requests. It can hold what the "
                "agent said, so share it with the same care as the traces.",
            ),
            class_="wrap",
        ),
    )
