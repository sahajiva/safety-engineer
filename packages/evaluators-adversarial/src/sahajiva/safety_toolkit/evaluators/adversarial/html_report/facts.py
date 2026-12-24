# SPDX-License-Identifier: Apache-2.0

"""Lists of names and values, and how the page writes the ones it shows twice."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import Markup, el, join
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import (
    mapping,
    string,
)

__all__ = ["agent_name", "facts_list", "when"]


def facts_list(facts: Sequence[tuple[str, object]], class_: str = "facts") -> Markup:
    return el(
        "dl",
        *(join(el("dt", name), el("dd", value)) for name, value in facts),
        class_=class_,
    )


def agent_name(report: Mapping[str, Any]) -> str:
    system = mapping(mapping(report.get("run_manifest")).get("system_under_test")).get("name")
    adapter = mapping(report.get("config_used")).get("adapter_spec")
    return string(system) or string(adapter) or "not recorded"


def when(value: object) -> str:
    """The time in UTC; text that is not a time is shown as it is."""
    if not isinstance(value, str):
        return "not recorded"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC)
    return f"{parsed:%Y-%m-%d %H:%M} UTC"
