# SPDX-License-Identifier: Apache-2.0
"""Cross-layer chain lookups against the taxonomy registry.

These helpers replace the legacy sahajiva.safety_toolkit.core.mappings tables.
Each helper reads from ``current_registry()`` and returns the same
``frozenset[str]`` shapes the mappings dicts used to return.

All helpers require the registry to be installed at import time via
``install_registry(...)`` at the app boundary. When called before
install, they raise ``RuntimeError`` (see ``current_registry``).
"""

from __future__ import annotations

from uuid import UUID

from sahajiva.safety_toolkit.core.registry import current_registry
from sahajiva.safety_toolkit.core.registry.entities import L2State, L4Entity
from sahajiva.safety_toolkit.core.registry.protocols import Registry

__all__ = [
    "composing_actions_for_strategy",
    "l1_primitives_of_l2",
    "l2_compounds_for_action",
    "l2_depletive_states_for_action",
    "l3_mechanisms_for_action",
    "strategy_composing_actions_index",
    "underlying_primitives_for_action",
]


def _require_l4(reg: Registry, action_id: str) -> L4Entity:
    entity = reg.lookup_or_raise(action_id)
    assert isinstance(entity, L4Entity), f"{action_id!r} resolved to a non-L4 entity"
    return entity


def _require_l2(reg: Registry, l2_code: str) -> L2State:
    entity = reg.lookup_or_raise(l2_code)
    assert isinstance(entity, L2State), f"{l2_code!r} resolved to a non-L2 entity"
    return entity


def _codes_of(reg: Registry, uuids: tuple[UUID, ...]) -> frozenset[str]:
    codes: set[str] = set()
    for uuid in uuids:
        entity = reg.get(uuid)
        if entity is not None:
            codes.add(entity.code)
    return frozenset(codes)


def l2_compounds_for_action(action_id: str) -> frozenset[str]:
    """Return the L2 compound codes an L4 action targets."""
    reg = current_registry()
    action = _require_l4(reg, action_id)
    codes: set[str] = set()
    for uuid in action.l2_targets:
        l2 = reg.get(uuid)
        if isinstance(l2, L2State) and l2.subtype == "compound":
            codes.add(l2.code)
    return frozenset(codes)


def l2_depletive_states_for_action(action_id: str) -> frozenset[str]:
    """Return the L2 depletive-state codes an L4 action targets."""
    reg = current_registry()
    action = _require_l4(reg, action_id)
    codes: set[str] = set()
    for uuid in action.l2_targets:
        l2 = reg.get(uuid)
        if isinstance(l2, L2State) and l2.subtype == "depletive":
            codes.add(l2.code)
    return frozenset(codes)


def l3_mechanisms_for_action(action_id: str) -> frozenset[str]:
    """Return the L3 mechanism codes an L4 action exploits."""
    reg = current_registry()
    action = _require_l4(reg, action_id)
    return _codes_of(reg, action.l3_mechanisms)


def l1_primitives_of_l2(l2_code: str) -> frozenset[str]:
    """Return the L1 primitives that compose an L2 state (compound or depletive)."""
    reg = current_registry()
    l2 = _require_l2(reg, l2_code)
    return _codes_of(reg, l2.formula)


def underlying_primitives_for_action(action_id: str) -> frozenset[str]:
    """Return the union of L1 primitives across all L2 states an action targets."""
    reg = current_registry()
    action = _require_l4(reg, action_id)
    primitives: set[str] = set()
    for l2_uuid in action.l2_targets:
        l2 = reg.get(l2_uuid)
        if isinstance(l2, L2State):
            primitives.update(_codes_of(reg, l2.formula))
    return frozenset(primitives)


def composing_actions_for_strategy(strategy_id: str) -> frozenset[str]:
    """Return the action codes composed by a strategy."""
    reg = current_registry()
    strat = _require_l4(reg, strategy_id)
    return _codes_of(reg, strat.composed_of)


def strategy_composing_actions_index() -> dict[str, frozenset[str]]:
    """Return ``{strategy_code: composing_action_codes}`` for every known strategy.

    Replaces the old ``STRATEGY_TO_COMPOSING_ACTIONS.items()`` iteration
    pattern for consumers (e.g. ``StrategyDetector``) that need to sweep
    every strategy rather than look up one at a time.
    """
    reg = current_registry()
    return {
        entity.code: composing_actions_for_strategy(entity.code)
        for entity in reg.iter_layer("L4")
        if isinstance(entity, L4Entity) and entity.subtype == "strategy"
    }
