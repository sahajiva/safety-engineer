# SPDX-License-Identifier: Apache-2.0

"""Names, groups and links of taxonomy codes, for a page read without a registry."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

from sahajiva.safety_toolkit.core.registry import (
    L2State,
    L4Entity,
    SeverityExpr,
    canonical_code,
    current_registry,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.values import mapping, string
from sahajiva.safety_toolkit.scorecard.labels import (
    UNKNOWN_GROUP,
    describe_codes,
    missing_pack_note,
)

__all__ = ["Names", "base_severity", "linked_codes"]


class Names:
    """Looks a code up in the installed registry, then in the report's own names."""

    def __init__(self, taxonomy: Mapping[str, Any]) -> None:
        self._saved = {canonical_code(code): mapping(entry) for code, entry in taxonomy.items()}

    def name(self, code: str) -> str | None:
        """The display name; ``None`` if unknown or if it only repeats the code."""
        label = describe_codes([code]).get(code)
        saved = self._saved.get(code, {}).get("display_name")
        name = label.display_name if label else string(saved)
        return None if name is None or name.upper() == code else name

    def group(self, code: str) -> str:
        label = describe_codes([code]).get(code)
        if label:
            return label.group
        return string(self._saved.get(code, {}).get("group")) or UNKNOWN_GROUP

    def missing(self, code: str) -> str | None:
        """Why the code has no name, or ``None`` if it has one."""
        if describe_codes([code]) or self._saved.get(code):
            return None
        return missing_pack_note(code) or "this code is not in the installed taxonomy"


def base_severity(code: str) -> str | None:
    """The registry's severity floor for an L4 action."""
    entity = current_registry().lookup(code)
    if not isinstance(entity, L4Entity):
        return None
    severity = entity.base_severity
    return severity.floor if isinstance(severity, SeverityExpr) else severity


def linked_codes(code: str) -> tuple[list[str], list[str], list[str]]:
    """The L3, L2 and L1 codes the registry links to an L4 action."""
    registry = current_registry()
    entity = registry.lookup(code)
    if not isinstance(entity, L4Entity):
        return [], [], []

    def codes(uuids: Iterable[UUID]) -> list[str]:
        found = (registry.get(uuid) for uuid in uuids)
        return sorted({linked.code for linked in found if linked is not None})

    primitives: set[str] = set()
    for uuid in entity.l2_targets:
        state = registry.get(uuid)
        if isinstance(state, L2State):
            primitives.update(codes(state.formula))
    return codes(entity.l3_mechanisms), codes(entity.l2_targets), sorted(primitives)
