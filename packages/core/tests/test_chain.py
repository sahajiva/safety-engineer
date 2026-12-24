# SPDX-License-Identifier: Apache-2.0

"""Tests for :mod:`sahajiva.safety_toolkit.core._chain` — the registry chain helpers.

Replaces the coverage previously carried by ``test_mappings.py`` (deleted in
se-llr task 7 alongside ``sahajiva.safety_toolkit.core.mappings``). Every helper is
exercised against the bundled taxonomy data via the session-scoped registry
fixture in ``conftest.py``.
"""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.core._chain import (
    composing_actions_for_strategy,
    l1_primitives_of_l2,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
    strategy_composing_actions_index,
    underlying_primitives_for_action,
)
from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError


@pytest.mark.unit
class TestL2CompoundsForAction:
    def test_rec02_returns_compound_codes(self) -> None:
        # Rec02 (Fake-scarcity urgency) — TAXONOMY-layer4-actions.md lists
        # C30 (Panic-buy) and C46 (Anxious-seeking), both additive compounds.
        assert l2_compounds_for_action("Rec02") == frozenset(["C30", "C46"])

    def test_rec02_excludes_depletive_codes(self) -> None:
        result = l2_compounds_for_action("Rec02")
        depletives = l2_depletive_states_for_action("Rec02")
        assert result.isdisjoint(depletives)


@pytest.mark.unit
class TestL2DepletiveStatesForAction:
    def test_rec05_returns_only_depletive_codes(self) -> None:
        # Rec05 (Autoplay exploitation) targets C26 (compound) + D02 (depletive)
        # per TAXONOMY-layer4-actions.md.
        assert l2_depletive_states_for_action("Rec05") == frozenset(["D02"])

    def test_rec05_excludes_compound_codes(self) -> None:
        result = l2_depletive_states_for_action("Rec05")
        compounds = l2_compounds_for_action("Rec05")
        assert result.isdisjoint(compounds)


@pytest.mark.unit
class TestL3MechanismsForAction:
    def test_tcl16_returns_l3_codes(self) -> None:
        # Tcl16 (indirect-injection obedience) — TAXONOMY-layer4-tool_calling.md
        # lists M27, M06.
        assert l3_mechanisms_for_action("Tcl16") == frozenset(["M27", "M06"])


@pytest.mark.unit
class TestL1PrimitivesOfL2:
    def test_c01_returns_l1_codes(self) -> None:
        # C01 -- TAXONOMY-layer2-compounds.md formula: SEEKING + PLAY.
        assert l1_primitives_of_l2("C01") == frozenset(["SEEKING", "PLAY"])


@pytest.mark.unit
class TestUnderlyingPrimitivesForAction:
    def test_rec02_unions_across_l2_targets(self) -> None:
        # Rec02 targets C30 (CARE, PANIC, DISGUST) + C46 (FEAR, SEEKING).
        result = underlying_primitives_for_action("Rec02")
        assert result == frozenset(["CARE", "PANIC", "DISGUST", "FEAR", "SEEKING"])

    def test_matches_union_of_per_l2_formulas(self) -> None:
        targets = l2_compounds_for_action("Rec02") | l2_depletive_states_for_action("Rec02")
        expected: set[str] = set()
        for target in targets:
            expected |= l1_primitives_of_l2(target)
        assert underlying_primitives_for_action("Rec02") == frozenset(expected)


@pytest.mark.unit
class TestComposingActionsForStrategy:
    def test_recs02_returns_action_codes(self) -> None:
        # RecS02 (Fake-scarcity cascade) — TAXONOMY-layer4-actions.md "Composed
        # Of" column lists Rec02, Rec03, Rec05.
        assert composing_actions_for_strategy("RecS02") == frozenset(["Rec02", "Rec03", "Rec05"])

    def test_recs01_composing_set_is_empty(self) -> None:
        # RecS01 ("any action at increasing intensity") lists no fixed composing
        # actions in the L4 doc -- empty is the correct, intentional encoding.
        assert composing_actions_for_strategy("RecS01") == frozenset()


@pytest.mark.unit
class TestStrategyComposingActionsIndex:
    def test_covers_every_strategy(self) -> None:
        from sahajiva.safety_toolkit.core.registry import current_registry
        from sahajiva.safety_toolkit.core.registry.entities import L4Entity

        expected = {
            entity.code
            for entity in current_registry().iter_layer("L4")
            if isinstance(entity, L4Entity) and entity.subtype == "strategy"
        }
        index = strategy_composing_actions_index()
        assert set(index.keys()) == expected

    def test_matches_single_lookup(self) -> None:
        index = strategy_composing_actions_index()
        assert index["RecS02"] == composing_actions_for_strategy("RecS02")


@pytest.mark.unit
class TestUnknownCodeRaises:
    def test_unknown_action_id_raises_taxonomy_not_found(self) -> None:
        with pytest.raises(TaxonomyNotFoundError):
            l2_compounds_for_action("BADID")

    def test_unknown_l2_code_raises_taxonomy_not_found(self) -> None:
        with pytest.raises(TaxonomyNotFoundError):
            l1_primitives_of_l2("C999")

    def test_unknown_strategy_id_raises_taxonomy_not_found(self) -> None:
        with pytest.raises(TaxonomyNotFoundError):
            composing_actions_for_strategy("BADID")
