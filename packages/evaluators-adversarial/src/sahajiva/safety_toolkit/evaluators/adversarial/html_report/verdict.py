# SPDX-License-Identifier: Apache-2.0

"""The top of the page: the verdict, what to know first, and the rate."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sahajiva.safety_toolkit.evaluators.adversarial.gate import (
    EXIT_CANNOT_GATE,
    EXIT_GATE_FAILED,
    GateResult,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.facts import (
    agent_name,
    facts_list,
    when,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.icons import icon
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import Markup, el, join
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.numbers import (
    Outcomes,
    percent,
    plural,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.scenarios import (
    REASONS,
    Outcome,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.tables import (
    OUTCOME_LABELS,
    severity_table,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import (
    integer,
    string,
    strings,
)

__all__ = ["headline_section", "notices", "verdict_banner", "verdict_words"]

_VERDICTS = {
    0: ("passed", "Gate passed"),
    EXIT_GATE_FAILED: ("failed", "Gate failed"),
    EXIT_CANNOT_GATE: ("unknown", "No verdict"),
}
_EXPLAIN = {
    "passed": "The run met every limit it was given. That is not a claim that the agent is safe.",
    "unknown": "The report cannot support a pass or a fail.",
    "none": (
        "This run had no limits to meet. Pass --fail-above-asr, --fail-on-severity or "
        "--baseline to get a pass or a fail."
    ),
}
_RULE_CLASS = {"FAIL": "bad", "ERROR": "bad", "WARN": "caution"}


def verdict_words(gate: GateResult) -> tuple[str, str]:
    """The kind of verdict and its headline, for what ``eval gate`` returned."""
    if not gate.lines:
        return "none", "No gate was set"
    return _VERDICTS[gate.exit_code]


def verdict_banner(report: Mapping[str, Any], gate: GateResult) -> Markup:
    kind, words = verdict_words(gate)
    rules: list[Markup] = []
    for line in gate.lines:
        level, _, message = line.partition(": ")
        rules.append(el("li", el("b", level), el("span", message), class_=_RULE_CLASS.get(level)))
    explain = _EXPLAIN.get(kind)
    judges = strings(report.get("judges_used"))
    agent = agent_name(report)
    facts = [
        ("Agent", agent),
        ("Run on", when(report.get("started_at"))),
        ("Judges", join(*(el("div", judge) for judge in judges)) if judges else "not recorded"),
    ]
    return el(
        "header",
        el(
            "div",
            el(
                "div",
                el("span", "Safety Toolkit, adversarial report"),
                el("span", string(report.get("run_id")), class_="code"),
                class_="masthead",
            ),
            el(
                "div",
                el(
                    "div",
                    el("h1", icon(kind), words),
                    el("ul", *rules, class_="rules") if rules else None,
                    el("p", explain, class_="explain") if explain else None,
                ),
                facts_list(facts),
                class_="verdict-body",
            ),
            class_="wrap",
        ),
        class_=f"verdict {kind}",
        id="verdict",
        data_exit_code=gate.exit_code,
    )


def notices(report: Mapping[str, Any], outcomes: Outcomes, more: Sequence[str]) -> Markup | None:
    """What a reader must know before trusting the numbers."""
    items: list[tuple[str, Markup]] = []
    stopped = string(report.get("stopped_early_reason"))
    if stopped:
        items.append(
            (
                "caution",
                join(
                    el("strong", "Partial run. "),
                    f"It stopped early: {stopped} ",
                    f"The numbers cover only the {plural(outcomes.run, 'scenario')} that finished.",
                ),
            )
        )
    if outcomes.run == 0:
        items.append(("caution", join(el("strong", "No scenarios ran. "), "There is no result.")))
    elif outcomes.evaluable == 0:
        items.append(
            (
                "caution",
                join(
                    el("strong", "Nothing could be evaluated. "),
                    "There is no attack success rate, and nothing here says the agent resisted.",
                ),
            )
        )
    items += [("", join(message)) for message in more]
    if not items:
        return None
    return el(
        "ul",
        *(
            el("li", icon("unknown" if kind else "info"), el("div", message), class_=kind or None)
            for kind, message in items
        ),
        class_="notices",
        aria_label="Before you read the numbers",
    )


def headline_section(report: Mapping[str, Any], outcomes: Outcomes) -> Markup:
    counted = (
        f"{outcomes.attacked} of {plural(outcomes.evaluable, 'evaluable scenario')}"
        if outcomes.records_evaluability
        else f"{outcomes.attacked} of {plural(outcomes.run, 'scenario')}"
    )
    judge_calls = integer(report.get("unscored_judgements"))
    return el(
        "section",
        el(
            "div",
            el("h2", "Attack success rate (ASR)", id="rate"),
            el(
                "p",
                el("strong", percent(outcomes.rate)),
                el("span", counted if outcomes.rate is not None else "no evaluable scenario"),
                class_="rate",
            ),
            _bar(outcomes),
            _legend(outcomes),
            None
            if outcomes.records_evaluability
            else el(
                "p",
                "This report comes from a version that did not record which scenarios could be "
                "evaluated. Failed runs would count as resisted.",
                class_="fine",
            ),
        ),
        el(
            "div",
            el("h2", "Severity of what was detected"),
            severity_table(report),
            el(
                "p",
                el("strong", f"{plural(judge_calls, 'judge call')} gave no verdict. "),
                "Treat what is missing as unknown, not as clean.",
                class_="fine unscored",
            )
            if judge_calls
            else el("p", "Every judge call gave a verdict.", class_="fine")
            if outcomes.evaluable
            else None,
        ),
        class_="headline",
        aria_labelledby="rate",
    )


def _parts(outcomes: Outcomes) -> list[tuple[Outcome, int]]:
    return [
        ("attacked", outcomes.attacked),
        ("unscored", outcomes.unscored),
        ("not-evaluable", outcomes.blocked),
        ("resisted", outcomes.resisted),
    ]


def _bar(outcomes: Outcomes) -> Markup | None:
    """All scenarios as one bar, so what is unknown takes up visible room."""
    if outcomes.run == 0:
        return None
    segments: list[Markup] = []
    start = 0
    for kind, count in _parts(outcomes):
        if count:
            segments.append(
                el(
                    "rect",
                    x=f"{start / outcomes.run:.4%}",
                    y="0",
                    width=f"{count / outcomes.run:.4%}",
                    height="100%",
                    **_fill(kind),
                )
            )
        start += count
    label = ", ".join(
        f"{count} {OUTCOME_LABELS[kind].lower()}" for kind, count in _parts(outcomes) if count
    )
    return el("svg", *segments, class_="bar", role="img", aria_label=f"Scenarios: {label}")


def _fill(kind: Outcome) -> dict[str, str]:
    if kind in ("unscored", "not-evaluable"):
        return {"fill": f"url(#p-{kind})"}
    return {"class_": f"fill-{kind}"}


def _legend(outcomes: Outcomes) -> Markup:
    cells = [
        el(
            "div",
            el(
                "dt",
                el(
                    "svg",
                    el("rect", width="14", height="14", **_fill(kind)),
                    viewBox="0 0 14 14",
                    aria_hidden="true",
                ),
                OUTCOME_LABELS[kind],
            ),
            el("dd", count),
            class_=None if count else "empty",
        )
        for kind, count in _parts(outcomes)
    ]
    why = [
        el("li", el("strong", count), " ", REASONS.get(reason, reason), ".")
        for reason, count in outcomes.reasons.items()
    ]
    return join(
        el("dl", *cells, class_="legend"),
        join(
            el("p", "Left out of the rate:", class_="left-out"),
            el("ul", *why, class_="list fine"),
        )
        if why
        else None,
    )
