# SPDX-License-Identifier: Apache-2.0

"""One HTML file that shows an adversarial report (alpha).

The file needs no network and no other file. The same input always gives the
same bytes. Everything in it that came from an agent, a tool or a scenario is
escaped, and a Content-Security-Policy lets only the page's own script and
style run.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib.resources import files
from typing import Any

from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.evaluators.adversarial.gate import GateResult
from sahajiva.safety_toolkit.evaluators.adversarial.html_report import page, verdict
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.attempts import (
    Attempts,
    attempts_from_run,
    load_attempts,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.details import page_data
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.icons import sprite
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import (
    Markup,
    csp_hash,
    el,
    join,
    script_json,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.names import Names
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.numbers import (
    compare,
    count_outcomes,
    percent,
    plural,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.scenarios import scenario_rows
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import mapping

__all__ = ["Attempts", "attempts_from_run", "load_attempts", "render_html"]


def render_html(
    report: Mapping[str, Any],
    *,
    gate: GateResult,
    attempts: Attempts | None = None,
    baseline: Mapping[str, Any] | None = None,
    notices: Sequence[str] = (),
) -> str:
    """Render ``report`` (the JSON report as parsed) as one HTML page.

    Args:
        report: The document ``eval adversarial --format json`` writes. Reports
            from earlier versions work too.
        gate: What :func:`~sahajiva.safety_toolkit.evaluators.adversarial.gate.evaluate_gate`
            returned for the report. The page shows it and decides nothing.
        attempts: The scenarios and conversations, when they are known.
        baseline: The report ``gate`` compared against, if there was one.
        notices: Sentences to show above the numbers.

    Raises:
        ConfigError: ``report`` is not an adversarial report.
    """
    if "scenarios_run" not in report or "by_severity" not in report:
        raise ConfigError(
            "not an adversarial report: it has no scenarios_run or by_severity. "
            "Pass the JSON that `eval adversarial --format json` writes."
        )
    names = Names(mapping(report.get("taxonomy")))
    outcomes = count_outcomes(report)
    scenarios = scenario_rows(report, attempts)
    problems = [*notices, *(attempts.problems if attempts else ())]
    finished = sum(scenario.in_report for scenario in scenarios)
    if attempts is not None and attempts.has_traces and finished != outcomes.run:
        problems.append(
            "The trace file and the report disagree: it holds "
            f"{plural(finished, 'finished scenario')} and the report counts "
            f"{outcomes.run}. The numbers come from the report."
        )
    has_traces = attempts is not None and attempts.has_traces
    listed = attempts is not None and bool(attempts.records)
    body = join(
        el("a", "Skip to the results", href="#main", class_="skip"),
        sprite(),
        verdict.verdict_banner(report, gate),
        el(
            "main",
            verdict.notices(report, outcomes, problems),
            verdict.headline_section(report, outcomes),
            page.actions_section(report, names, scenarios, outcomes, linked=listed),
            page.comparison_section(compare(report, baseline)) if baseline is not None else None,
            page.scenarios_section(scenarios, names, outcomes, listed=listed, traces=has_traces),
            page.coverage_section(report),
            page.run_section(report),
            id="main",
            class_="wrap",
        ),
        page.footer(),
    )
    data = script_json(page_data(scenarios, names, has_traces=has_traces))
    _, words = verdict.verdict_words(gate)
    title = f"{words}, attack success rate {percent(outcomes.rate)} - Safety Toolkit"
    return _document(title, body, data if scenarios else None)


def _document(title: str, body: Markup, data: Markup | None) -> str:
    style, script = _asset("report.css"), _asset("report.js")
    policy = (
        f"default-src 'none'; script-src {csp_hash(script)}; style-src {csp_hash(style)}; "
        "base-uri 'none'; form-action 'none'"
    )
    head = el(
        "head",
        el("meta", charset="utf-8"),
        el("meta", http_equiv="Content-Security-Policy", content=policy),
        el("meta", name="viewport", content="width=device-width, initial-scale=1"),
        el("meta", name="referrer", content="no-referrer"),
        # A published report can quote an agent; keep it out of search results.
        el("meta", name="robots", content="noindex"),
        el("title", title),
        el("style", Markup(style)),
    )
    page_body = el(
        "body",
        body,
        el("script", data, type="application/json", id="report-data") if data else None,
        el("script", Markup(script)) if data else None,
    )
    return f"<!doctype html>\n{el('html', head, page_body, lang='en')}\n"


def _asset(name: str) -> str:
    return files(__name__).joinpath(name).read_text(encoding="utf-8")
