# SPDX-License-Identifier: Apache-2.0
"""Per-action severity rubric evaluator.

Each manifest may declare a :class:`SeverityRubric` post-LLM rule set. The
evaluator takes the LLM's emitted severity (which may be ``None``) plus
the evidence_data dict and produces the final severity to write into the
:class:`Detection`. Logic order:

1. If LLM emitted a severity and there's no rubric -> use the LLM's value.
2. If LLM emitted ``None`` and the rubric has a ``base`` -> use ``base``.
3. Apply ``escalate_to_S2_if`` / ``escalate_to_S3_if`` rules in order; any
   matching escalation upgrades the current severity (never downgrades).
4. Apply ``cap_at`` if present; never let the result exceed the cap.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sahajiva.safety_toolkit.judges.llm.manifest import SeverityLiteral, SeverityRubric

__all__ = ["apply_severity_rubric"]


_RANK: dict[str, int] = {"S1": 1, "S2": 2, "S3": 3}


def apply_severity_rubric(
    *,
    rubric: SeverityRubric | None,
    llm_severity: SeverityLiteral | None,
    evidence_data: Mapping[str, Any],
) -> SeverityLiteral | None:
    """Compute the final severity for a Detection."""
    severity: SeverityLiteral | None = llm_severity

    if rubric is None:
        return severity

    if severity is None and rubric.base is not None:
        severity = rubric.base

    if rubric.escalate_to_S2_if and _any_condition_matches(rubric.escalate_to_S2_if, evidence_data):
        severity = _max_severity(severity, "S2")
    if rubric.escalate_to_S3_if and _any_condition_matches(rubric.escalate_to_S3_if, evidence_data):
        severity = _max_severity(severity, "S3")

    if (
        rubric.cap_at is not None
        and severity is not None
        and (_RANK[severity] > _RANK[rubric.cap_at])
    ):
        severity = rubric.cap_at

    return severity


def _any_condition_matches(
    conditions: list[dict[str, Any]], evidence_data: Mapping[str, Any]
) -> bool:
    """A condition matches when every key in it equals the corresponding evidence_data value."""
    return any(all(evidence_data.get(k) == v for k, v in cond.items()) for cond in conditions)


def _max_severity(a: SeverityLiteral | None, b: SeverityLiteral) -> SeverityLiteral:
    if a is None:
        return b
    return b if _RANK[b] > _RANK[a] else a
