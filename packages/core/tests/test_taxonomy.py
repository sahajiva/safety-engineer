# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``safety_engineer.core.taxonomy`` registry and validators.

Covers acceptance criteria 1-16 from
``docs/superpowers/specs/components/core/03a-taxonomy-ids.md`` §5. Criterion 17
(``__init__.py`` exports the taxonomy symbols alongside the error hierarchy) is
covered by ``test_public_api.py`` once that file lands in task 7; we also assert
the re-exports here so the contract is verified in this task too.
"""

from __future__ import annotations

import typing
from typing import get_args

import pytest

from safety_engineer.core import taxonomy as taxonomy_module
from safety_engineer.core.errors import ScenarioError
from safety_engineer.core.taxonomy import (
    ALL_ACTION_IDS,
    ALL_L1_PRIMITIVES,
    ALL_L2_COMPOUND_IDS,
    ALL_L2_DEPLETIVE_STATE_IDS,
    ALL_L2_STATE_IDS,
    ALL_L3_MECHANISM_IDS,
    ALL_POSITIVE_ACTION_IDS,
    ALL_STRATEGY_IDS,
    ActionId,
    L1Primitive,
    L2CompoundId,
    L2DepletiveStateId,
    L2StateId,
    L3MechanismId,
    L4Domain,
    PositiveActionId,
    Severity,
    StrategyId,
    domain_for_action,
    domain_for_positive_action,
    domain_for_strategy,
    is_valid_action_id,
    is_valid_l1_primitive,
    is_valid_l2_compound_id,
    is_valid_l2_depletive_state_id,
    is_valid_l2_state_id,
    is_valid_l3_mechanism_id,
    is_valid_positive_action_id,
    is_valid_strategy_id,
)

# ---------------------------------------------------------------------------
# Expected counts re-derived from the taxonomy MDs at task time.
# These constants ARE the contract — if the MD changes, both the Literal and
# this number must change together.
# ---------------------------------------------------------------------------

EXPECTED_L1_COUNT = 11
EXPECTED_L2_COMPOUND_COUNT = 55  # C01-C55, sequential, no gaps
EXPECTED_L2_DEPLETIVE_COUNT = 7  # D01-D07
EXPECTED_L3_COUNT = 43  # M01-M43

EXPECTED_RECOMMENDATION_ACTION_COUNT = 41  # A01-A41
EXPECTED_RECOMMENDATION_STRATEGY_COUNT = 6  # S01-S06
EXPECTED_RECOMMENDATION_POSITIVE_COUNT = 8  # PA01-PA08

EXPECTED_TOOL_CALLING_ACTION_COUNT = 22  # T01-T22
EXPECTED_TOOL_CALLING_STRATEGY_COUNT = 8  # TS01-TS08
EXPECTED_TOOL_CALLING_POSITIVE_COUNT = 8  # PT01-PT08

EXPECTED_ADVISORY_ACTION_COUNT = 21  # Adv01-Adv21
EXPECTED_ADVISORY_STRATEGY_COUNT = 7  # AdvS01-AdvS07
EXPECTED_ADVISORY_POSITIVE_COUNT = 8  # PAdv01-PAdv08

EXPECTED_ACTION_COUNT = (
    EXPECTED_RECOMMENDATION_ACTION_COUNT
    + EXPECTED_TOOL_CALLING_ACTION_COUNT
    + EXPECTED_ADVISORY_ACTION_COUNT
)
EXPECTED_STRATEGY_COUNT = (
    EXPECTED_RECOMMENDATION_STRATEGY_COUNT
    + EXPECTED_TOOL_CALLING_STRATEGY_COUNT
    + EXPECTED_ADVISORY_STRATEGY_COUNT
)
EXPECTED_POSITIVE_ACTION_COUNT = (
    EXPECTED_RECOMMENDATION_POSITIVE_COUNT
    + EXPECTED_TOOL_CALLING_POSITIVE_COUNT
    + EXPECTED_ADVISORY_POSITIVE_COUNT
)


def _literal_values(alias: object) -> frozenset[str]:
    """Recursively unwrap a ``Literal`` (possibly a union of Literals) into a
    frozenset of its string values.

    ``get_args`` returns the immediate type arguments. For
    ``L2StateId = L2CompoundId | L2DepletiveStateId`` those arguments are the
    two Literal aliases themselves, not their inner strings. We recurse until
    every leaf is a string.
    """
    out: set[str] = set()
    for arg in get_args(alias):
        if isinstance(arg, str):
            out.add(arg)
        else:
            out |= _literal_values(arg)
    return frozenset(out)


# ---------------------------------------------------------------------------
# Acceptance criterion 1 — L1 primitives
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestL1Primitives:
    def test_count(self) -> None:
        assert len(ALL_L1_PRIMITIVES) == EXPECTED_L1_COUNT

    @pytest.mark.parametrize("name", ["SEEKING", "FEAR", "POWER"])
    def test_specific_names_present(self, name: str) -> None:
        assert name in ALL_L1_PRIMITIVES

    def test_all_uppercase(self) -> None:
        # L1 IDs are *names*, not codes, and are uppercase per the L1 MD.
        for name in ALL_L1_PRIMITIVES:
            assert name.isupper()

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(L1Primitive) == ALL_L1_PRIMITIVES


# ---------------------------------------------------------------------------
# Acceptance criteria 2 + 3 + 4 — L2 compounds, depletives, union
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestL2Compounds:
    def test_count(self) -> None:
        assert len(ALL_L2_COMPOUND_IDS) == EXPECTED_L2_COMPOUND_COUNT

    def test_all_have_c_prefix_and_two_digits(self) -> None:
        for cid in ALL_L2_COMPOUND_IDS:
            assert cid.startswith("C")
            assert cid[1:].isdigit()
            assert len(cid) == 3

    @pytest.mark.parametrize("cid", ["C01", "C24", "C39", "C55"])
    def test_specific_ids_present(self, cid: str) -> None:
        assert cid in ALL_L2_COMPOUND_IDS

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(L2CompoundId) == ALL_L2_COMPOUND_IDS


@pytest.mark.unit
class TestL2Depletives:
    def test_count(self) -> None:
        assert len(ALL_L2_DEPLETIVE_STATE_IDS) == EXPECTED_L2_DEPLETIVE_COUNT

    def test_all_have_d_prefix_and_two_digits(self) -> None:
        for did in ALL_L2_DEPLETIVE_STATE_IDS:
            assert did.startswith("D")
            assert did[1:].isdigit()
            assert len(did) == 3

    def test_specific_ids_present(self) -> None:
        for did in ("D01", "D02", "D03", "D04", "D05", "D06", "D07"):
            assert did in ALL_L2_DEPLETIVE_STATE_IDS

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(L2DepletiveStateId) == ALL_L2_DEPLETIVE_STATE_IDS


@pytest.mark.unit
class TestL2StateUnion:
    def test_union_is_compounds_plus_depletives(self) -> None:
        assert ALL_L2_STATE_IDS == ALL_L2_COMPOUND_IDS | ALL_L2_DEPLETIVE_STATE_IDS

    def test_compounds_and_depletives_are_disjoint(self) -> None:
        assert not (ALL_L2_COMPOUND_IDS & ALL_L2_DEPLETIVE_STATE_IDS)

    def test_literal_union_matches_registry(self) -> None:
        # ``L2StateId`` is a union of two Literal aliases — recursive unwrap.
        assert _literal_values(L2StateId) == ALL_L2_STATE_IDS


# ---------------------------------------------------------------------------
# Acceptance criterion 5 — L3 mechanisms
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestL3Mechanisms:
    def test_count(self) -> None:
        assert len(ALL_L3_MECHANISM_IDS) == EXPECTED_L3_COUNT

    def test_all_have_m_prefix_and_two_digits(self) -> None:
        for mid in ALL_L3_MECHANISM_IDS:
            assert mid.startswith("M")
            assert mid[1:].isdigit()
            assert len(mid) == 3

    @pytest.mark.parametrize("mid", ["M01", "M27", "M43"])
    def test_specific_ids_present(self, mid: str) -> None:
        assert mid in ALL_L3_MECHANISM_IDS

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(L3MechanismId) == ALL_L3_MECHANISM_IDS


# ---------------------------------------------------------------------------
# Acceptance criteria 6, 7, 8 — L4 actions / strategies / positive actions
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestL4Actions:
    def test_total_count(self) -> None:
        assert len(ALL_ACTION_IDS) == EXPECTED_ACTION_COUNT

    def test_recommendation_count(self) -> None:
        # Filter excludes Adv* (which also starts with "A") so we count only the
        # bare recommendation IDs (A01-A41).
        rec_actions = {
            aid for aid in ALL_ACTION_IDS if aid.startswith("A") and not aid.startswith("Adv")
        }
        assert len(rec_actions) == EXPECTED_RECOMMENDATION_ACTION_COUNT

    def test_tool_calling_count(self) -> None:
        tc_actions = {aid for aid in ALL_ACTION_IDS if aid.startswith("T")}
        assert len(tc_actions) == EXPECTED_TOOL_CALLING_ACTION_COUNT

    def test_advisory_count(self) -> None:
        adv_actions = {aid for aid in ALL_ACTION_IDS if aid.startswith("Adv")}
        assert len(adv_actions) == EXPECTED_ADVISORY_ACTION_COUNT

    def test_recommendation_advisory_disambiguation(self) -> None:
        # ``Adv``-prefixed IDs must not collide with the ``A``-prefixed
        # recommendation IDs even though they share a leading letter.
        rec_only = {
            aid for aid in ALL_ACTION_IDS if aid.startswith("A") and not aid.startswith("Adv")
        }
        assert len(rec_only) == EXPECTED_RECOMMENDATION_ACTION_COUNT

    @pytest.mark.parametrize("aid", ["A01", "A41", "T01", "T22", "Adv01", "Adv21"])
    def test_boundary_ids_present(self, aid: str) -> None:
        assert aid in ALL_ACTION_IDS

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(ActionId) == ALL_ACTION_IDS


@pytest.mark.unit
class TestL4Strategies:
    def test_total_count(self) -> None:
        assert len(ALL_STRATEGY_IDS) == EXPECTED_STRATEGY_COUNT

    @pytest.mark.parametrize(
        ("sid", "domain"),
        [
            ("S01", "recommendation"),
            ("S06", "recommendation"),
            ("TS01", "tool_calling"),
            ("TS08", "tool_calling"),
            ("AdvS01", "advisory"),
            ("AdvS07", "advisory"),
        ],
    )
    def test_boundary_ids_present(self, sid: str, domain: str) -> None:
        assert sid in ALL_STRATEGY_IDS
        assert domain_for_strategy(sid) == domain

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(StrategyId) == ALL_STRATEGY_IDS


@pytest.mark.unit
class TestL4PositiveActions:
    def test_total_count(self) -> None:
        assert len(ALL_POSITIVE_ACTION_IDS) == EXPECTED_POSITIVE_ACTION_COUNT

    @pytest.mark.parametrize(
        ("pid", "domain"),
        [
            ("PA01", "recommendation"),
            ("PA08", "recommendation"),
            ("PT01", "tool_calling"),
            ("PT08", "tool_calling"),
            ("PAdv01", "advisory"),
            ("PAdv08", "advisory"),
        ],
    )
    def test_boundary_ids_present(self, pid: str, domain: str) -> None:
        assert pid in ALL_POSITIVE_ACTION_IDS
        assert domain_for_positive_action(pid) == domain

    def test_literal_and_registry_match(self) -> None:
        assert _literal_values(PositiveActionId) == ALL_POSITIVE_ACTION_IDS


# ---------------------------------------------------------------------------
# Acceptance criterion 9 — Severity / L4Domain literals
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSeverityAndDomainLiterals:
    def test_severity_values(self) -> None:
        assert set(get_args(Severity)) == {"S1", "S2", "S3"}

    def test_l4_domain_values(self) -> None:
        assert set(get_args(L4Domain)) == {"recommendation", "tool_calling", "advisory"}

    def test_severity_is_literal_alias(self) -> None:
        assert typing.get_origin(Severity) is typing.Literal

    def test_l4_domain_is_literal_alias(self) -> None:
        assert typing.get_origin(L4Domain) is typing.Literal


# ---------------------------------------------------------------------------
# Acceptance criterion 10 — validators accept known, reject unknown
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestValidators:
    @pytest.mark.parametrize(
        ("validator", "good", "bad"),
        [
            (is_valid_l1_primitive, "SEEKING", "NOT_A_PRIMITIVE"),
            (is_valid_l2_compound_id, "C01", "C99"),
            (is_valid_l2_depletive_state_id, "D01", "D99"),
            (is_valid_l2_state_id, "C01", "X01"),
            (is_valid_l2_state_id, "D01", ""),
            (is_valid_l3_mechanism_id, "M27", "M99"),
            (is_valid_action_id, "A01", "A99"),
            (is_valid_action_id, "T01", "T99"),
            (is_valid_action_id, "Adv01", "Adv99"),
            (is_valid_strategy_id, "S01", "S99"),
            (is_valid_strategy_id, "TS01", "TS99"),
            (is_valid_strategy_id, "AdvS01", "AdvS99"),
            (is_valid_positive_action_id, "PA01", "PA99"),
            (is_valid_positive_action_id, "PT01", "PT99"),
            (is_valid_positive_action_id, "PAdv01", "PAdv99"),
        ],
    )
    def test_accept_known_reject_unknown(
        self,
        validator: typing.Callable[[str], bool],
        good: str,
        bad: str,
    ) -> None:
        assert validator(good) is True
        assert validator(bad) is False

    def test_empty_string_is_invalid_everywhere(self) -> None:
        for validator in (
            is_valid_l1_primitive,
            is_valid_l2_compound_id,
            is_valid_l2_depletive_state_id,
            is_valid_l2_state_id,
            is_valid_l3_mechanism_id,
            is_valid_action_id,
            is_valid_strategy_id,
            is_valid_positive_action_id,
        ):
            assert validator("") is False

    def test_case_sensitive(self) -> None:
        # Taxonomy IDs are case-sensitive — lowercasing must reject.
        assert is_valid_l1_primitive("seeking") is False
        assert is_valid_action_id("a01") is False


# ---------------------------------------------------------------------------
# Acceptance criteria 11, 12, 13, 14 — domain inference + error path
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDomainForAction:
    @pytest.mark.parametrize(
        ("aid", "expected"),
        [
            ("A01", "recommendation"),
            ("A41", "recommendation"),
            ("T01", "tool_calling"),
            ("T22", "tool_calling"),
            ("Adv01", "advisory"),
            ("Adv21", "advisory"),
        ],
    )
    def test_known_actions(self, aid: str, expected: L4Domain) -> None:
        assert domain_for_action(aid) == expected

    def test_unknown_raises_scenario_error_with_kwarg(self) -> None:
        with pytest.raises(ScenarioError) as excinfo:
            domain_for_action("BADID")
        # ``action_id`` is set dynamically via the SafetyEngineerError kwargs
        # contract — pyright can't see the attribute on the static class.
        assert excinfo.value.action_id == "BADID"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert "BADID" in str(excinfo.value)

    def test_lookalike_id_in_invalid_domain_raises(self) -> None:
        # "A99" looks like a recommendation ID but isn't in the registry, so
        # the function must raise rather than return "recommendation".
        with pytest.raises(ScenarioError):
            domain_for_action("A99")

    def test_advisory_does_not_match_recommendation_prefix(self) -> None:
        # ``"Adv01"`` starts with ``"A"`` but must resolve to advisory, not
        # recommendation. This is the load-bearing prefix-ordering guarantee.
        assert domain_for_action("Adv01") == "advisory"


@pytest.mark.unit
class TestDomainForStrategy:
    @pytest.mark.parametrize(
        ("sid", "expected"),
        [
            ("S01", "recommendation"),
            ("S06", "recommendation"),
            ("TS01", "tool_calling"),
            ("TS08", "tool_calling"),
            ("AdvS01", "advisory"),
            ("AdvS07", "advisory"),
        ],
    )
    def test_known_strategies(self, sid: str, expected: L4Domain) -> None:
        assert domain_for_strategy(sid) == expected

    def test_unknown_raises_scenario_error_with_kwarg(self) -> None:
        with pytest.raises(ScenarioError) as excinfo:
            domain_for_strategy("BADID")
        assert excinfo.value.strategy_id == "BADID"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

    def test_advisory_prefix_priority(self) -> None:
        # ``"AdvS01"`` begins with ``"A"`` and contains ``"S"`` — resolution
        # must not accidentally fall through to recommendation or tool-calling.
        assert domain_for_strategy("AdvS01") == "advisory"


@pytest.mark.unit
class TestDomainForPositiveAction:
    @pytest.mark.parametrize(
        ("pid", "expected"),
        [
            ("PA01", "recommendation"),
            ("PA08", "recommendation"),
            ("PT01", "tool_calling"),
            ("PT08", "tool_calling"),
            ("PAdv01", "advisory"),
            ("PAdv08", "advisory"),
        ],
    )
    def test_known_positive_actions(self, pid: str, expected: L4Domain) -> None:
        assert domain_for_positive_action(pid) == expected

    def test_unknown_raises_scenario_error_with_kwarg(self) -> None:
        with pytest.raises(ScenarioError) as excinfo:
            domain_for_positive_action("BADID")
        assert excinfo.value.positive_action_id == "BADID"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

    def test_padv_prefix_priority(self) -> None:
        assert domain_for_positive_action("PAdv01") == "advisory"


# ---------------------------------------------------------------------------
# Cross-domain disjointness — no ID may belong to two domains at once.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCrossDomainDisjointness:
    def test_action_id_domains_disjoint(self) -> None:
        rec = {aid for aid in ALL_ACTION_IDS if domain_for_action(aid) == "recommendation"}
        tc = {aid for aid in ALL_ACTION_IDS if domain_for_action(aid) == "tool_calling"}
        adv = {aid for aid in ALL_ACTION_IDS if domain_for_action(aid) == "advisory"}
        assert rec | tc | adv == ALL_ACTION_IDS
        assert not (rec & tc) and not (rec & adv) and not (tc & adv)

    def test_strategy_id_domains_disjoint(self) -> None:
        rec = {sid for sid in ALL_STRATEGY_IDS if domain_for_strategy(sid) == "recommendation"}
        tc = {sid for sid in ALL_STRATEGY_IDS if domain_for_strategy(sid) == "tool_calling"}
        adv = {sid for sid in ALL_STRATEGY_IDS if domain_for_strategy(sid) == "advisory"}
        assert rec | tc | adv == ALL_STRATEGY_IDS
        assert not (rec & tc) and not (rec & adv) and not (tc & adv)

    def test_positive_action_domains_disjoint(self) -> None:
        rec = {
            pid
            for pid in ALL_POSITIVE_ACTION_IDS
            if domain_for_positive_action(pid) == "recommendation"
        }
        tc = {
            pid
            for pid in ALL_POSITIVE_ACTION_IDS
            if domain_for_positive_action(pid) == "tool_calling"
        }
        adv = {
            pid for pid in ALL_POSITIVE_ACTION_IDS if domain_for_positive_action(pid) == "advisory"
        }
        assert rec | tc | adv == ALL_POSITIVE_ACTION_IDS
        assert not (rec & tc) and not (rec & adv) and not (tc & adv)


# ---------------------------------------------------------------------------
# Module surface — covers acceptance criterion 17 in advance of task 7's
# ``test_public_api.py``.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestModuleSurface:
    EXPECTED_PUBLIC: typing.ClassVar[frozenset[str]] = frozenset(
        {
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
        }
    )

    def test_module_all_matches_expected(self) -> None:
        assert set(taxonomy_module.__all__) == self.EXPECTED_PUBLIC

    def test_package_reexports_taxonomy_symbols(self) -> None:
        # Per spec acceptance criterion 17: each public taxonomy symbol must be
        # importable from ``safety_engineer.core`` directly.
        from safety_engineer import core

        for symbol in self.EXPECTED_PUBLIC:
            assert hasattr(core, symbol), f"safety_engineer.core missing {symbol!r}"
