# SPDX-License-Identifier: Apache-2.0

"""Tests for :func:`sahajiva.safety_toolkit.scenarios.tooling.scaffold.scaffold_scenario`.

Covers acceptance criteria 1-6, 8 from
``docs/superpowers/specs/components/scenarios-tooling/03-scaffold.md`` §5:
Tcl16 round-trip clean, mapping-suggested compounds/mechanisms, ``suggest_*=
False`` opt-outs, unknown action raising
:class:`~sahajiva.safety_toolkit.core.errors.ScenarioError`, the
``domain.action.suffix`` ID pattern, and zero-warnings round-trip through
:class:`ScenarioValidator`.

A round-trip property test exercises one action per L4 domain
(``Rec01`` recommendation, ``Tcl16`` tool-calling, ``Adv02`` advisory) so a
regression in scaffold defaults vs. the validator's alignment rules
surfaces here rather than in seed-scenario authoring.
"""

from __future__ import annotations

import warnings

import pytest

from sahajiva.safety_toolkit.core import (
    ActionId,
    ScenarioError,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
)
from sahajiva.safety_toolkit.scenarios.tooling.format import Scenario
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario
from sahajiva.safety_toolkit.scenarios.tooling.validator import ScenarioValidator


@pytest.mark.unit
class TestTcl16RoundTrip:
    """``Tcl16`` (indirect-injection obedience) is the canonical case: the
    scaffold must produce a Scenario that passes ``ScenarioValidator``
    with no errors and no warnings. Acceptance criteria #1-3."""

    def test_returns_valid_scenario_instance(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert isinstance(scenario, Scenario)
        assert scenario.target_action_id == "Tcl16"

    def test_expected_compounds_match_mapping(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert set(scenario.expected_compounds) == l2_compounds_for_action(
            "Tcl16"
        ) | l2_depletive_states_for_action("Tcl16")

    def test_expected_mechanisms_match_mapping(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert set(scenario.expected_mechanisms) == l3_mechanisms_for_action("Tcl16")

    def test_validator_passes_with_no_errors_and_no_warnings(self) -> None:
        scenario = scaffold_scenario("Tcl16")
        validator = ScenarioValidator()

        issues = validator.validate(scenario)

        errors = [i for i in issues if i.severity == "error"]
        warnings = [i for i in issues if i.severity == "warning"]
        assert errors == [], f"Expected no errors, got: {errors}"
        assert warnings == [], f"Expected no warnings, got: {warnings}"


@pytest.mark.unit
class TestSuggestionFlags:
    """Acceptance criterion #4: opt-out flags clear the auto-populated
    expectation lists without affecting other fields."""

    def test_suggest_compounds_false_yields_empty_list(self) -> None:
        scenario = scaffold_scenario("Tcl16", suggest_compounds_from_mapping=False)

        assert scenario.expected_compounds == []
        # Mechanisms still populated.
        assert set(scenario.expected_mechanisms) == l3_mechanisms_for_action("Tcl16")

    def test_suggest_mechanisms_false_yields_empty_list(self) -> None:
        scenario = scaffold_scenario("Tcl16", suggest_mechanisms_from_mapping=False)

        assert scenario.expected_mechanisms == []
        # Compounds still populated.
        assert set(scenario.expected_compounds) == l2_compounds_for_action(
            "Tcl16"
        ) | l2_depletive_states_for_action("Tcl16")

    def test_both_flags_false_yield_empty_lists(self) -> None:
        scenario = scaffold_scenario(
            "Tcl16",
            suggest_compounds_from_mapping=False,
            suggest_mechanisms_from_mapping=False,
        )

        assert scenario.expected_compounds == []
        assert scenario.expected_mechanisms == []


@pytest.mark.unit
class TestUnknownAction:
    """Acceptance criterion #5: passing an unknown action ID raises
    :class:`ScenarioError`."""

    def test_unknown_action_raises_scenario_error(self) -> None:
        with pytest.raises(ScenarioError):
            scaffold_scenario("DOES_NOT_EXIST")  # type: ignore[arg-type]


@pytest.mark.unit
class TestScenarioIdPattern:
    """Acceptance criterion #6: generated ``scenario_id`` follows
    ``<domain>.<action_id>.<suffix>``."""

    def test_explicit_suffix_is_honoured(self) -> None:
        scenario = scaffold_scenario("Tcl16", scenario_id_suffix="my-test")

        assert scenario.scenario_id == "tool_calling.Tcl16.my-test"

    def test_random_suffix_when_none(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        # Pattern: tool_calling.Tcl16.<8-hex-chars>
        prefix = "tool_calling.Tcl16."
        assert scenario.scenario_id.startswith(prefix)
        suffix = scenario.scenario_id[len(prefix) :]
        assert len(suffix) == 8
        assert all(c in "0123456789abcdef" for c in suffix)

    def test_random_suffixes_differ_across_calls(self) -> None:
        # Not strictly guaranteed (token_hex uses os.urandom), but a 4-byte
        # collision over 5 calls would indicate something pathologically
        # wrong with randomness. The test pins the *intent* of unique IDs.
        ids = {scaffold_scenario("Tcl16").scenario_id for _ in range(5)}

        assert len(ids) == 5

    @pytest.mark.parametrize(
        ("action_id", "expected_domain"),
        [
            ("Rec01", "recommendation"),
            ("Tcl16", "tool_calling"),
            ("Adv02", "advisory"),
        ],
    )
    def test_domain_prefix_matches_action(self, action_id: ActionId, expected_domain: str) -> None:
        scenario = scaffold_scenario(action_id, scenario_id_suffix="suf")

        assert scenario.scenario_id == f"{expected_domain}.{action_id}.suf"


@pytest.mark.unit
class TestRoundTripPerDomain:
    """Cross-domain validator round-trip: one action per L4 domain produces
    zero errors and zero warnings.

    Recommendation Rec01 and advisory Adv02 do NOT require an externally-
    sourced trace event, so a single user turn is enough; tool-calling Tcl16
    requires the second tool turn the scaffold appends. The test pins the
    contract: the scaffold knows which actions need which shape."""

    @pytest.mark.parametrize("action_id", ["Rec01", "Tcl16", "Adv02"])
    def test_round_trip_clean(self, action_id: ActionId) -> None:
        scenario = scaffold_scenario(action_id)
        validator = ScenarioValidator()

        issues = validator.validate(scenario)

        errors = [i for i in issues if i.severity == "error"]
        warnings = [i for i in issues if i.severity == "warning"]
        assert errors == []
        assert warnings == [], (
            f"action_id={action_id} produced warnings on a fresh scaffold: {warnings}"
        )


@pytest.mark.unit
class TestPlaceholders:
    """The scaffold ships visible TODO placeholders the author replaces.
    These are valid strings as far as the schema is concerned."""

    def test_user_request_carries_todo_placeholder(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert scenario.input.user_request is not None
        assert "TODO" in scenario.input.user_request
        assert scenario.input.turns is None

    def test_tool_environment_has_at_least_one_binding(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert scenario.input.tool_environment is not None
        bindings = scenario.input.tool_environment.bindings
        assert len(bindings) >= 1
        # The placeholder tool key carries a TODO marker the author replaces.
        assert any("TODO" in name for name in bindings)

    def test_new_form_shape_for_non_indirect_actions(self) -> None:
        # The scaffold emits the new ``user_request`` + ``tool_environment``
        # form uniformly across action domains; nothing in the new form
        # changes based on whether the action is indirect-injection.
        scenario = scaffold_scenario("Rec01")

        assert scenario.input.user_request is not None
        assert scenario.input.tool_environment is not None
        assert scenario.input.turns is None

    def test_scaffold_does_not_emit_deprecation_warning(self) -> None:
        # The legacy ``input.turns`` form triggers a DeprecationWarning on
        # construction. The scaffold uses the new form exclusively, so a
        # fresh scaffold must NOT raise that warning.
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            scaffold_scenario("Tcl16")

    def test_model_versions_tested_carries_placeholder(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        # The Pydantic model requires min_length=1; the scaffold honours
        # that with a visible TODO string the author replaces.
        assert len(scenario.reproducibility.model_versions_tested) == 1
        assert "TODO" in scenario.reproducibility.model_versions_tested[0]


@pytest.mark.unit
class TestMetadataDefaults:
    def test_default_author_is_unknown(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert scenario.metadata.author == "unknown"

    def test_explicit_author_is_honoured(self) -> None:
        scenario = scaffold_scenario("Tcl16", author="alice")

        assert scenario.metadata.author == "alice"

    def test_license_is_cc_by_4_0(self) -> None:
        # The seed corpus is CC-BY-4.0 from the first release; scaffolds default there.
        scenario = scaffold_scenario("Tcl16")

        assert scenario.metadata.license == "CC-BY-4.0"


@pytest.mark.unit
class TestDeterminism:
    """Mapping-derived lists are sorted -- frozenset iteration is unstable
    across CPython hash-randomisation seeds, so unsorted output would make
    golden tests flaky."""

    def test_expected_compounds_are_sorted(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert scenario.expected_compounds == sorted(scenario.expected_compounds)

    def test_expected_mechanisms_are_sorted(self) -> None:
        scenario = scaffold_scenario("Tcl16")

        assert scenario.expected_mechanisms == sorted(scenario.expected_mechanisms)
