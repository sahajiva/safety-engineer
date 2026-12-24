# SPDX-License-Identifier: Apache-2.0

"""Names and groups for the taxonomy codes shown in reports.

Names come from the installed registry, so a customer pack brings its own.
The groups are the ones the generated taxonomy pages of the docs use, such as
"Tool-calling actions" or "Social compounds".
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from sahajiva.safety_toolkit.core.registry import Entity, L2State, L4Entity, current_registry

__all__ = [
    "UNKNOWN_GROUP",
    "TaxonomyLabel",
    "code_label",
    "describe_codes",
    "group_codes",
    "missing_pack_note",
]

UNKNOWN_GROUP = "Not in the installed taxonomy"
"""Group of the codes that have no registry entry."""

_L4_GROUPS = {
    "action": "actions",
    "strategy": "strategies",
    "positive_action": "positive actions",
}
# An L2 compound's description opens with its family: "Social compound of ...".
_L2_FAMILY = re.compile(r"^(.+?) compound\b")


class TaxonomyLabel(BaseModel):
    """What a reader needs to know about a code without a registry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    display_name: str
    group: str


def describe_codes(codes: Iterable[str]) -> dict[str, TaxonomyLabel]:
    """Return the name and group of each code the installed registry has.

    Codes without an entry are left out. Keys are sorted.
    """
    labels: dict[str, TaxonomyLabel] = {}
    for code in sorted(set(codes)):
        entity = current_registry().lookup(code)
        if entity is not None:
            labels[code] = TaxonomyLabel(display_name=entity.display_name, group=_group(entity))
    return labels


def code_label(code: str) -> str:
    """Return ``"<code> <name>"``, or the code and which pack is missing.

    An L1 name only repeats its code ("CARE Care"), so the code stands alone.
    """
    label = describe_codes([code]).get(code)
    if label is None:
        note = missing_pack_note(code)
        return f"{code} ({note})" if note else code
    return code if label.display_name.upper() == code else f"{code} {label.display_name}"


def missing_pack_note(code: str) -> str | None:
    """Say which pack an unregistered ``code`` needs; ``None`` if it names no pack."""
    prefix, separator, _ = code.partition(":")
    return f"the taxonomy pack for '{prefix}:' codes is not installed" if separator else None


def group_codes(codes: Iterable[str]) -> list[tuple[str, list[str]]]:
    """Sort ``codes`` into their groups: actions, strategies, then unknown codes."""
    codes = sorted(set(codes))
    labels = describe_codes(codes)
    groups: dict[str, list[str]] = {}
    for code in codes:
        label = labels.get(code)
        groups.setdefault(label.group if label else UNKNOWN_GROUP, []).append(code)

    def rank(group: str) -> tuple[bool, bool, str]:
        return (group == UNKNOWN_GROUP, group.endswith(" strategies"), group)

    return [(group, groups[group]) for group in sorted(groups, key=rank)]


def _group(entity: Entity) -> str:
    if isinstance(entity, L4Entity):
        domain = entity.domain.replace("_", "-").capitalize()
        return f"{domain} {_L4_GROUPS[entity.subtype]}"
    if isinstance(entity, L2State):
        if entity.subtype == "depletive":
            return "Depletive states"
        match = _L2_FAMILY.match(entity.description)
        family = match.group(1) if match else "Other"
        return f"{family.replace('Dark pattern', 'Dark-pattern')} compounds"
    if entity.layer == "L3":
        modulator = "modulator" in entity.description
        return "System modulators" if modulator else "Cognitive distortions"
    return "Primitives"
