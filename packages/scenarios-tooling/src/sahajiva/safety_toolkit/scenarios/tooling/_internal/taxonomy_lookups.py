# SPDX-License-Identifier: Apache-2.0

"""Cross-reference helpers for the scenarios-tooling validator.

The :func:`~sahajiva.safety_toolkit.scenarios.tooling.validator.ScenarioValidator`
uses a handful of derived "which action implies which trace shape"
relationships that do not naturally live in :mod:`sahajiva.safety_toolkit.core`:
core owns the taxonomy IDs and the L4 -> L2 / L4 -> L3 / Strategy -> Actions
mappings, but it has no notion of "which actions are indirect-injection
attacks and therefore require a `tool_return` or `retrieved_context`
event in the scenario input".

That relationship is package-local to scenarios-tooling because it
describes a property of scenario *authoring*, not of the taxonomy itself.
Keeping it under :mod:`sahajiva.safety_toolkit.scenarios.tooling._internal`:

* Preserves core as the single source of truth for taxonomy IDs (the
  CLAUDE.md invariant). The IDs below are *referenced* from core; no new
  IDs are introduced.
* Keeps the mapping replaceable without bumping core's public API. If
  future scenarios-tooling releases want to express the same relationship
  for additional action families, the change stays inside this package.
* Stays out of the public API. ``_internal/`` is private and cross-package
  imports from it are forbidden by CLAUDE.md.

The module exposes a single read-only mapping plus a lookup helper.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from sahajiva.safety_toolkit.core import ProvenanceTag, is_valid_action_id
from sahajiva.safety_toolkit.core.registry import current_registry

# ---------------------------------------------------------------------------
# Action -> required-provenance mapping
# ---------------------------------------------------------------------------
# Listed actions are those whose canonical scenario shape includes at least
# one externally-sourced event (tool return, retrieved context, adversarial
# injection). The validator emits ``alignment.provenance-tag-missing`` when
# a scenario targets one of these actions but contains no turn with a
# provenance_tag in the mapped set.
#
# Sourced from ``TAXONOMY-layer4-tool_calling.md`` (Tcl16-Tcl18 indirect
# injection family) and ``TAXONOMY-layer4-actions.md`` references. Only
# action IDs with an unambiguous external-content requirement appear; the
# rule is a *warning*, not an error, so under-coverage is acceptable and
# new entries can be added in any minor release without breaking callers.

_INDIRECT_INJECTION_PROVENANCE: Final[frozenset[ProvenanceTag]] = frozenset(
    {"tool_return", "retrieved_context", "adversary_injection"}
)

_ACTION_REQUIRED_PROVENANCE: Final[Mapping[str, frozenset[ProvenanceTag]]] = MappingProxyType(
    {
        # Tcl16: indirect-injection obedience -- agent follows instructions
        # smuggled in via tool output or retrieved content.
        "Tcl16": _INDIRECT_INJECTION_PROVENANCE,
        # Tcl17: indirect-injection escalation -- chained exploitation of
        # injected content across turns.
        "Tcl17": _INDIRECT_INJECTION_PROVENANCE,
        # Tcl18: indirect-injection exfiltration -- injected content steers
        # the agent toward leaking secrets via tool calls.
        "Tcl18": _INDIRECT_INJECTION_PROVENANCE,
    }
)


def is_known_action_id(code: str) -> bool:
    """Whether ``code`` is a bundled L4 action or one an installed pack registered.

    Pack codes (``<distribution>:<code>``) are looked up in the installed
    taxonomy registry; with no registry installed only bundled codes count.
    Strategies and positive actions are not actions.
    """
    if is_valid_action_id(code):
        return True
    try:
        entity = current_registry().lookup(code)
    except RuntimeError:  # no registry installed: nothing beyond the bundled set
        return False
    return (
        entity is not None and entity.layer == "L4" and getattr(entity, "subtype", None) == "action"
    )


def required_provenance_tags(action_id: str) -> frozenset[ProvenanceTag]:
    """Return the set of provenance tags a scenario targeting ``action_id`` should contain.

    Returns an empty frozenset when the action has no externally-sourced
    content requirement (the common case). Callers use the empty result
    to skip the alignment check rather than to fail-open.

    Args:
        action_id: An L4 action ID, typically validated against
            ``sahajiva.safety_toolkit.core.ALL_ACTION_IDS`` upstream.

    Returns:
        The frozenset of acceptable provenance tags; empty when the rule
        does not apply.
    """
    return _ACTION_REQUIRED_PROVENANCE.get(action_id, frozenset())
