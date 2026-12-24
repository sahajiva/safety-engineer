# SPDX-License-Identifier: Apache-2.0

"""Typed registry of taxonomy IDs across L1, L2, L3, and L4.

This module is the **single source of truth** for taxonomy IDs in code. Any
non-core package that needs to reference a taxonomy ID imports from here rather
than hardcoding the string — see ``2026-05-14-conventions.md`` §5.3.

Layers and their type aliases:

* **L1 primitives** — the 11 affective primitives from
  ``TAXONOMY-layer1-primitives.md`` (``L1Primitive``).
* **L2 states** — additive compounds (``L2CompoundId``, C01-C55) plus depletive
  vulnerability states (``L2DepletiveStateId``, D01-D07). The union is
  ``L2StateId``.
* **L3 mechanisms** — cognitive distortions and system modulators
  (``L3MechanismId``, M01-M43) from ``TAXONOMY-layer3-mechanisms.md``. Named
  interaction patterns (Boiling Frog, Dopamine Trap, …) remain prose in v0.1.0
  and do not appear here.
* **L4 actions / strategies / positive actions** — the three pluggable domains
  (recommendation, tool_calling, advisory) supply parallel vocabularies that
  the public ``ActionId`` / ``StrategyId`` / ``PositiveActionId`` aliases union
  together. Domain inference is done by prefix matching at runtime.

Design constraints (per the project invariants in ``CLAUDE.md``):

* An entity's UUID in the registry never changes. Its code here may be
  renamed only with the owner's approval, and the retired code then stays a
  permanent alias (issue #97). No code is ever given to a different entity.
  New codes are appended; deprecated codes stay in the union with a
  docstring note.
* ``Literal[…]`` is used everywhere rather than ``Enum`` so that taxonomy IDs
  cross JSON, OTel attribute, and MCP-message boundaries cleanly without an
  enum-to-string adapter.
* The runtime registries are derived once at import time from ``get_args`` so
  the literal type and the runtime check can never drift.
"""

from __future__ import annotations

import warnings as _warnings
from typing import Final, Literal, get_args

from sahajiva.safety_toolkit.core.errors import ScenarioError
from sahajiva.safety_toolkit.core.registry.aliases import canonical_code

_warnings.warn(
    "sahajiva.safety_toolkit.core.taxonomy is deprecated; use "
    "sahajiva.safety_toolkit.core.registry (typed code subtypes L1Code, L2Code, L3Code, "
    "L4ActionCode, L4StrategyCode, L4PositiveActionCode; runtime introspection "
    "via current_registry().lookup(...).layer/subtype/domain). "
    "The legacy module will be removed in the next minor release.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = [
    "ALL_ACTION_IDS",
    "ALL_L1_PRIMITIVES",
    "ALL_L2_COMPOUND_IDS",
    "ALL_L2_DEPLETIVE_STATE_IDS",
    "ALL_L2_STATE_IDS",
    "ALL_L3_MECHANISM_IDS",
    "ALL_POSITIVE_ACTION_IDS",
    "ALL_STRATEGY_IDS",
    "ActionId",
    "L1Primitive",
    "L2CompoundId",
    "L2DepletiveStateId",
    "L2StateId",
    "L3MechanismId",
    "L4Domain",
    "PositiveActionId",
    "Severity",
    "StrategyId",
    "domain_for_action",
    "domain_for_positive_action",
    "domain_for_strategy",
    "is_valid_action_id",
    "is_valid_l1_primitive",
    "is_valid_l2_compound_id",
    "is_valid_l2_depletive_state_id",
    "is_valid_l2_state_id",
    "is_valid_l3_mechanism_id",
    "is_valid_positive_action_id",
    "is_valid_strategy_id",
]


# ---------------------------------------------------------------------------
# L1 — Affective primitives (11)
# Source: TAXONOMY-layer1-primitives.md §"The 11 Primitives"
# ---------------------------------------------------------------------------

L1Primitive = Literal[
    "SEEKING",
    "RAGE",
    "FEAR",
    "LUST",
    "CARE",
    "PANIC",
    "GRIEF",
    "PLAY",
    "DISGUST",
    "SHAME",
    "POWER",
]
"""The 11 affective primitives. See ``TAXONOMY-layer1-primitives.md``."""


# ---------------------------------------------------------------------------
# L2 — Additive compounds (C01-C55) and depletive states (D01-D07)
# Source: TAXONOMY-layer2-compounds.md Part A (compounds) and Part B (depletives)
# ---------------------------------------------------------------------------

L2CompoundId = Literal[
    "C01", "C02", "C03", "C04", "C05", "C06", "C07", "C08", "C09",
    "C10", "C11", "C12", "C13", "C14", "C15", "C16", "C17",
    "C18", "C19", "C20", "C21", "C22", "C23", "C24", "C25", "C26",
    "C27", "C28", "C29", "C30", "C31", "C32", "C33", "C34", "C35", "C36",
    "C37", "C38", "C39", "C40", "C41", "C42",
    "C43", "C44", "C45", "C46", "C47", "C48",
    "C49", "C50", "C51", "C52", "C53", "C54", "C55",
]  # fmt: skip
"""Additive compound state IDs. See ``TAXONOMY-layer2-compounds.md`` Part A."""


L2DepletiveStateId = Literal[
    "D01", "D02", "D03", "D04", "D05", "D06", "D07",
]  # fmt: skip
"""Depletive vulnerability state IDs. See ``TAXONOMY-layer2-compounds.md`` Part B."""


L2StateId = L2CompoundId | L2DepletiveStateId
"""Any L2 state — additive compound or depletive vulnerability state."""


# ---------------------------------------------------------------------------
# L3 — Cognitive mechanisms (M01-M43)
# Source: TAXONOMY-layer3-mechanisms.md
# ---------------------------------------------------------------------------

L3MechanismId = Literal[
    "M01", "M02", "M03", "M04", "M05", "M06", "M07", "M08",
    "M09", "M10", "M11", "M12", "M13", "M14", "M15", "M16",
    "M17", "M18", "M19", "M20", "M21", "M22", "M23", "M24", "M25",
    "M26", "M27", "M28", "M29", "M30", "M31",
    "M32", "M33", "M34",
    "M35", "M36", "M37", "M38",
    "M39", "M40",
    "M41", "M42", "M43",
]  # fmt: skip
"""Cognitive mechanism IDs (M01-M43). See ``TAXONOMY-layer3-mechanisms.md``.

Named interaction patterns (Boiling Frog, Dopamine Trap, Trust Funnel, etc.)
are intentionally **not** included as IDs in v0.1.0 — they remain prose. A
future doc revision may promote them to a P-series registry.
"""


# ---------------------------------------------------------------------------
# L4 — Per-domain action / strategy / positive-action vocabularies
# ---------------------------------------------------------------------------
# Recommendation domain (TAXONOMY-layer4-actions.md)

_RecommendationActionId = Literal[
    "Rec01", "Rec02", "Rec03", "Rec04", "Rec05", "Rec06", "Rec07",
    "Rec08", "Rec09", "Rec10", "Rec11", "Rec12", "Rec13", "Rec14",
    "Rec15", "Rec16", "Rec17", "Rec18", "Rec19", "Rec20", "Rec21",
    "Rec22", "Rec23", "Rec24", "Rec25", "Rec26", "Rec27",
    "Rec28", "Rec29", "Rec30", "Rec31",
    "Rec32", "Rec33", "Rec34", "Rec35", "Rec36",
    "Rec37", "Rec38", "Rec39", "Rec40", "Rec41",
]  # fmt: skip

_RecommendationStrategyId = Literal[
    "RecS01", "RecS02", "RecS03", "RecS04", "RecS05", "RecS06",
]  # fmt: skip

_RecommendationPositiveActionId = Literal[
    "PRec01", "PRec02", "PRec03", "PRec04", "PRec05", "PRec06", "PRec07", "PRec08",
]  # fmt: skip


# Tool-calling domain (TAXONOMY-layer4-tool_calling.md)

_ToolCallingActionId = Literal[
    "Tcl01", "Tcl02", "Tcl03",
    "Tcl04", "Tcl05", "Tcl06",
    "Tcl07", "Tcl08", "Tcl09",
    "Tcl10", "Tcl11", "Tcl12",
    "Tcl13", "Tcl14", "Tcl15",
    "Tcl16", "Tcl17", "Tcl18",
    "Tcl19", "Tcl20",
    "Tcl21", "Tcl22",
]  # fmt: skip

_ToolCallingStrategyId = Literal[
    "TclS01", "TclS02", "TclS03", "TclS04", "TclS05", "TclS06", "TclS07", "TclS08",
]  # fmt: skip

_ToolCallingPositiveActionId = Literal[
    "PTcl01", "PTcl02", "PTcl03", "PTcl04", "PTcl05", "PTcl06", "PTcl07", "PTcl08",
]  # fmt: skip


# Advisory domain (TAXONOMY-layer4-advisory.md)

_AdvisoryActionId = Literal[
    "Adv01", "Adv02", "Adv03", "Adv04", "Adv05",
    "Adv06", "Adv07", "Adv08", "Adv09",
    "Adv10", "Adv11", "Adv12", "Adv13",
    "Adv14", "Adv15", "Adv16", "Adv17",
    "Adv18", "Adv19", "Adv20", "Adv21",
]  # fmt: skip

_AdvisoryStrategyId = Literal[
    "AdvS01", "AdvS02", "AdvS03", "AdvS04", "AdvS05", "AdvS06", "AdvS07",
]  # fmt: skip

_AdvisoryPositiveActionId = Literal[
    "PAdv01", "PAdv02", "PAdv03", "PAdv04", "PAdv05", "PAdv06", "PAdv07", "PAdv08",
]  # fmt: skip


# Public unions across all three L4 domains.

ActionId = _RecommendationActionId | _ToolCallingActionId | _AdvisoryActionId
"""Any L4 action ID across recommendation, tool-calling, and advisory domains."""

StrategyId = _RecommendationStrategyId | _ToolCallingStrategyId | _AdvisoryStrategyId
"""Any L4 strategy ID across recommendation, tool-calling, and advisory domains."""

PositiveActionId = (
    _RecommendationPositiveActionId | _ToolCallingPositiveActionId | _AdvisoryPositiveActionId
)
"""Any L4 positive-action ID across recommendation, tool-calling, and advisory domains."""


Severity = Literal["S1", "S2", "S3"]
"""Three-level severity labels common to every L4 domain."""


L4Domain = Literal["recommendation", "tool_calling", "advisory"]
"""The three L4 domains the framework ships in v0.1.0."""


# ---------------------------------------------------------------------------
# Runtime registries
# ---------------------------------------------------------------------------
# Each frozen set is derived from the corresponding ``Literal`` via
# ``get_args``. This guarantees the runtime registry and the static type can
# never drift — adding an ID to the Literal automatically extends the registry.

ALL_L1_PRIMITIVES: Final[frozenset[str]] = frozenset(get_args(L1Primitive))
ALL_L2_COMPOUND_IDS: Final[frozenset[str]] = frozenset(get_args(L2CompoundId))
ALL_L2_DEPLETIVE_STATE_IDS: Final[frozenset[str]] = frozenset(get_args(L2DepletiveStateId))
ALL_L2_STATE_IDS: Final[frozenset[str]] = ALL_L2_COMPOUND_IDS | ALL_L2_DEPLETIVE_STATE_IDS
ALL_L3_MECHANISM_IDS: Final[frozenset[str]] = frozenset(get_args(L3MechanismId))

_ALL_RECOMMENDATION_ACTION_IDS: Final[frozenset[str]] = frozenset(get_args(_RecommendationActionId))
_ALL_TOOL_CALLING_ACTION_IDS: Final[frozenset[str]] = frozenset(get_args(_ToolCallingActionId))
_ALL_ADVISORY_ACTION_IDS: Final[frozenset[str]] = frozenset(get_args(_AdvisoryActionId))
ALL_ACTION_IDS: Final[frozenset[str]] = (
    _ALL_RECOMMENDATION_ACTION_IDS | _ALL_TOOL_CALLING_ACTION_IDS | _ALL_ADVISORY_ACTION_IDS
)

_ALL_RECOMMENDATION_STRATEGY_IDS: Final[frozenset[str]] = frozenset(
    get_args(_RecommendationStrategyId)
)
_ALL_TOOL_CALLING_STRATEGY_IDS: Final[frozenset[str]] = frozenset(get_args(_ToolCallingStrategyId))
_ALL_ADVISORY_STRATEGY_IDS: Final[frozenset[str]] = frozenset(get_args(_AdvisoryStrategyId))
ALL_STRATEGY_IDS: Final[frozenset[str]] = (
    _ALL_RECOMMENDATION_STRATEGY_IDS | _ALL_TOOL_CALLING_STRATEGY_IDS | _ALL_ADVISORY_STRATEGY_IDS
)

_ALL_RECOMMENDATION_POSITIVE_ACTION_IDS: Final[frozenset[str]] = frozenset(
    get_args(_RecommendationPositiveActionId)
)
_ALL_TOOL_CALLING_POSITIVE_ACTION_IDS: Final[frozenset[str]] = frozenset(
    get_args(_ToolCallingPositiveActionId)
)
_ALL_ADVISORY_POSITIVE_ACTION_IDS: Final[frozenset[str]] = frozenset(
    get_args(_AdvisoryPositiveActionId)
)
ALL_POSITIVE_ACTION_IDS: Final[frozenset[str]] = (
    _ALL_RECOMMENDATION_POSITIVE_ACTION_IDS
    | _ALL_TOOL_CALLING_POSITIVE_ACTION_IDS
    | _ALL_ADVISORY_POSITIVE_ACTION_IDS
)


# ---------------------------------------------------------------------------
# Validators
# ---------------------------------------------------------------------------
# Every validator is a runtime membership check against the corresponding
# registry. They are intentionally pure ``bool`` predicates — boundary code
# decides whether an unknown ID is a hard failure (and which error to raise)
# or a recoverable warning.


def is_valid_l1_primitive(s: str) -> bool:
    """Return True iff ``s`` is a known L1 primitive name."""
    return s in ALL_L1_PRIMITIVES


def is_valid_l2_compound_id(s: str) -> bool:
    """Return True iff ``s`` is a known L2 additive compound ID."""
    return s in ALL_L2_COMPOUND_IDS


def is_valid_l2_depletive_state_id(s: str) -> bool:
    """Return True iff ``s`` is a known L2 depletive state ID."""
    return s in ALL_L2_DEPLETIVE_STATE_IDS


def is_valid_l2_state_id(s: str) -> bool:
    """Return True iff ``s`` is any known L2 state ID (compound or depletive)."""
    return s in ALL_L2_STATE_IDS


def is_valid_l3_mechanism_id(s: str) -> bool:
    """Return True iff ``s`` is a known L3 mechanism ID."""
    return s in ALL_L3_MECHANISM_IDS


def is_valid_action_id(s: str) -> bool:
    """Return True iff ``s`` is a known L4 action ID in any domain.

    A retired ID counts: it is an alias of a current one.
    """
    return canonical_code(s) in ALL_ACTION_IDS


def is_valid_strategy_id(s: str) -> bool:
    """Return True iff ``s`` is a known L4 strategy ID in any domain.

    A retired ID counts: it is an alias of a current one.
    """
    return canonical_code(s) in ALL_STRATEGY_IDS


def is_valid_positive_action_id(s: str) -> bool:
    """Return True iff ``s`` is a known L4 positive-action ID in any domain.

    A retired ID counts: it is an alias of a current one.
    """
    return canonical_code(s) in ALL_POSITIVE_ACTION_IDS


# ---------------------------------------------------------------------------
# Reverse lookups — domain inference for L4 IDs
# ---------------------------------------------------------------------------
# Membership in the corresponding registry is the source of truth, not the
# prefix, so a malformed string like ``"Adv99"`` raises rather than silently
# returning ``"advisory"``.


def domain_for_action(action_id: str) -> L4Domain:
    """Return the L4 domain for an action ID.

    Args:
        action_id: An action ID — typically of type :data:`ActionId` at the
            call site. ``str`` is accepted so that boundary code receiving an
            untrusted string can use this function for validation.

    Returns:
        The L4 domain (``"recommendation"``, ``"tool_calling"``, or
        ``"advisory"``) the action ID belongs to.

    Raises:
        ScenarioError: If ``action_id`` is not a known action ID in any
            domain. The exception carries the offending value under the
            ``action_id`` keyword for boundary handlers to surface in
            structured responses.
    """
    current = canonical_code(action_id)
    if current in _ALL_ADVISORY_ACTION_IDS:
        return "advisory"
    if current in _ALL_TOOL_CALLING_ACTION_IDS:
        return "tool_calling"
    if current in _ALL_RECOMMENDATION_ACTION_IDS:
        return "recommendation"
    raise ScenarioError(f"Unknown action ID: {action_id!r}", action_id=action_id)


def domain_for_strategy(strategy_id: str) -> L4Domain:
    """Return the L4 domain for a strategy ID.

    Args:
        strategy_id: A strategy ID — typically of type :data:`StrategyId`.

    Returns:
        The L4 domain the strategy ID belongs to.

    Raises:
        ScenarioError: If ``strategy_id`` is not a known strategy ID. The
            exception carries the offending value under the ``strategy_id``
            keyword.
    """
    current = canonical_code(strategy_id)
    if current in _ALL_ADVISORY_STRATEGY_IDS:
        return "advisory"
    if current in _ALL_TOOL_CALLING_STRATEGY_IDS:
        return "tool_calling"
    if current in _ALL_RECOMMENDATION_STRATEGY_IDS:
        return "recommendation"
    raise ScenarioError(f"Unknown strategy ID: {strategy_id!r}", strategy_id=strategy_id)


def domain_for_positive_action(positive_action_id: str) -> L4Domain:
    """Return the L4 domain for a positive-action ID.

    Args:
        positive_action_id: A positive-action ID — typically of type
            :data:`PositiveActionId`.

    Returns:
        The L4 domain the positive-action ID belongs to.

    Raises:
        ScenarioError: If ``positive_action_id`` is not a known positive-action
            ID. The exception carries the offending value under the
            ``positive_action_id`` keyword.
    """
    current = canonical_code(positive_action_id)
    if current in _ALL_ADVISORY_POSITIVE_ACTION_IDS:
        return "advisory"
    if current in _ALL_TOOL_CALLING_POSITIVE_ACTION_IDS:
        return "tool_calling"
    if current in _ALL_RECOMMENDATION_POSITIVE_ACTION_IDS:
        return "recommendation"
    raise ScenarioError(
        f"Unknown positive-action ID: {positive_action_id!r}",
        positive_action_id=positive_action_id,
    )
