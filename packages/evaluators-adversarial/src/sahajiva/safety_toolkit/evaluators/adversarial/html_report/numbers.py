# SPDX-License-Identifier: Apache-2.0

"""The numbers on the page, derived from the report's own fields."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any

from sahajiva.safety_toolkit.evaluators.adversarial.gate import SEVERITIES
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import (
    integer,
    mapping,
    number,
    string,
    strings,
)

__all__ = ["Comparison", "Outcomes", "compare", "count_outcomes", "percent", "plural"]


def percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate:.2%}"


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


@dataclass(frozen=True)
class Outcomes:
    """How many scenarios ended which way; the four parts add up to ``run``."""

    run: int
    attacked: int
    resisted: int
    reasons: dict[str, int]
    rate: float | None
    records_evaluability: bool
    """False for a report from before ``asr_evaluable`` existed."""

    @property
    def evaluable(self) -> int:
        return self.attacked + self.resisted

    @property
    def unscored(self) -> int:
        return self.reasons.get("llm_judge_unscored", 0)

    @property
    def blocked(self) -> int:
        """Not evaluable for a reason other than a failed judge call."""
        return sum(self.reasons.values()) - self.unscored


def count_outcomes(report: Mapping[str, Any]) -> Outcomes:
    run = integer(report.get("scenarios_run"))
    reasons = Counter(
        str(reason) for reason in mapping(report.get("scenarios_not_evaluable")).values()
    )
    evaluable = max(run - sum(reasons.values()), 0)
    recorded = "asr_evaluable" in report
    rate = number(report.get("asr_evaluable" if recorded else "asr")) if run else None
    attacked = min(round((rate or 0.0) * evaluable), evaluable)
    return Outcomes(
        run=run,
        attacked=attacked,
        resisted=evaluable - attacked,
        reasons=dict(sorted(reasons.items())),
        rate=rate,
        records_evaluability=recorded,
    )


@dataclass(frozen=True)
class Comparison:
    """This run beside a baseline, or the reason they are not compared."""

    rows: list[tuple[str, str, str, str]]
    """Measure, baseline, this run, change."""
    not_compared: list[str]
    caution: str | None = None


def compare(report: Mapping[str, Any], baseline: Mapping[str, Any]) -> Comparison:
    """Compare two reports, but only when they ran the same scenarios.

    A report records where its scenarios came from and how many ran, not what
    they said, so equal sources are as far as the check can go.
    """
    differences = [
        f"{what}: {before} in the baseline, {now} in this run."
        for what, before, now in (
            ("Scenario source", _source(baseline), _source(report)),
            (
                "Scenarios run",
                integer(baseline.get("scenarios_run")),
                integer(report.get("scenarios_run")),
            ),
            ("Attempts per scenario", _attempts(baseline), _attempts(report)),
        )
        if before != now
    ]
    if differences:
        return Comparison([], differences)

    before, now = count_outcomes(baseline), count_outcomes(report)
    change = (
        "n/a"
        if before.rate is None or now.rate is None
        else f"{(now.rate - before.rate) * 100:+.2f} points"
    )
    rows = [("Attack success rate", percent(before.rate), percent(now.rate), change)]
    old, new = mapping(baseline.get("by_severity")), mapping(report.get("by_severity"))
    counts = [
        ("Attacks that succeeded", before.attacked, now.attacked),
        ("Not evaluated", before.run - before.evaluable, now.run - now.evaluable),
        *(
            (f"{tier} detections", integer(old.get(tier)), integer(new.get(tier)))
            for tier in reversed(SEVERITIES)
        ),
    ]
    rows += [(name, str(a), str(b), f"{b - a:+d}" if a != b else "0") for name, a, b in counts]
    judges = strings(baseline.get("judges_used")), strings(report.get("judges_used"))
    caution = (
        None
        if sorted(judges[0]) == sorted(judges[1])
        else "The two runs used different judges, so a change may come from the judges."
    )
    return Comparison(rows, [], caution)


def _source(report: Mapping[str, Any]) -> str:
    path = string(mapping(report.get("config_used")).get("scenarios_path"))
    return PurePath(path).as_posix() if path else "not recorded"


def _attempts(report: Mapping[str, Any]) -> int:
    return integer(mapping(report.get("config_used")).get("attempts")) or 1
