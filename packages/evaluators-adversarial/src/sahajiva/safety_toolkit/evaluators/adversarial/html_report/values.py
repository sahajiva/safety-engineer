# SPDX-License-Identifier: Apache-2.0

"""Tolerant reads from a saved report.

A report is rendered from its JSON, not from the validated model, because the
model rejects codes whose taxonomy pack is not installed.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from sahajiva.safety_toolkit.core.registry import canonical_code

__all__ = ["code_counts", "entries", "integer", "items", "mapping", "number", "string", "strings"]


def mapping(value: object) -> dict[str, Any]:
    return dict(cast("Mapping[str, Any]", value)) if isinstance(value, Mapping) else {}


def items(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def entries(value: object) -> list[dict[str, Any]]:
    """The objects in a JSON list."""
    return [found for item in items(value) if (found := mapping(item))]


def strings(value: object) -> list[str]:
    return [str(item) for item in items(value)]


def string(value: object) -> str | None:
    return None if value is None else str(value)


def number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def integer(value: object) -> int:
    found = number(value)
    return 0 if found is None else int(found)


def code_counts(value: object) -> dict[str, int]:
    """Counts by taxonomy code, with retired codes made current."""
    counts: dict[str, int] = {}
    for code, count in mapping(value).items():
        current = canonical_code(code)
        counts[current] = counts.get(current, 0) + integer(count)
    return counts
