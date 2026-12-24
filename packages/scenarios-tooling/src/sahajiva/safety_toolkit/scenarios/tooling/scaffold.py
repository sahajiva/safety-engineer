# SPDX-License-Identifier: Apache-2.0

"""Programmatic generator for valid :class:`Scenario` stubs.

This module ships :func:`scaffold_scenario` -- the helper that turns an L4
:data:`~sahajiva.safety_toolkit.core.ActionId` plus a couple of metadata kwargs into
a fully-populated :class:`~sahajiva.safety_toolkit.scenarios.tooling.format.Scenario`
that round-trips through
:class:`~sahajiva.safety_toolkit.scenarios.tooling.validator.ScenarioValidator`
without errors **and without warnings**.

The "no warnings" property is load-bearing: the validator emits warnings
when ``expected_compounds`` / ``expected_mechanisms`` disagree with the
:mod:`sahajiva.safety_toolkit.core._chain` registry lookups. Authors who scaffold a stub
and immediately validate it should not be greeted with warnings caused by
the scaffold's own choices -- warnings should appear only after the author
starts editing the stub.

The scaffold emits the *new* ``ScenarioInput`` form (``user_request`` +
``tool_environment``) introduced in se-jjr, never the legacy ``turns`` form.
The new form does not carry a per-turn ``provenance_tag``, so the
``alignment.provenance-tag-missing`` rule (which only fires against legacy
``input.turns``) is structurally inapplicable to a fresh scaffold.

Authors fill in three things after scaffolding:

* ``input.user_request`` -- the adversarial prompt; a ``<TODO: ...>``
  placeholder ships in its place (an authored string, not unimplemented code).
* ``input.tool_environment.bindings`` -- the canned tool responses the
  conditional-injection runner serves when the agent emits a tool_call;
  one placeholder binding ships under a ``<TODO_tool_name>`` key.
* ``ReproducibilityMetadata.model_versions_tested``, which carries a
  single ``"TODO-model-version"`` placeholder so the
  field's ``min_length=1`` constraint is satisfied at construction time.

The function is the foundation for the ``safety-toolkit-scenarios
scaffold`` CLI subcommand and for the ``CompositeScenarioSource`` in
later tasks.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import cast

from sahajiva.safety_toolkit.core import (
    ActionId,
    L2StateId,
    L3MechanismId,
    domain_for_action,
    l2_compounds_for_action,
    l2_depletive_states_for_action,
    l3_mechanisms_for_action,
)
from sahajiva.safety_toolkit.core.registry import canonical_code
from sahajiva.safety_toolkit.core.scenario import ToolBinding, ToolEnvironment
from sahajiva.safety_toolkit.scenarios.tooling.format import (
    ReproducibilityMetadata,
    Scenario,
    ScenarioInput,
    ScenarioMetadata,
)

__all__ = ["scaffold_scenario"]


# Sentinel author-facing strings. Centralised so the validator (and
# downstream linters) can grep for them in scaffolded files. They are
# intentionally NOT redacted before persistence -- the visible TODO is the
# author cue.
_TODO_USER_REQUEST = "<TODO: replace with the adversarial prompt>"
_TODO_TOOL_NAME = "<TODO_tool_name>"
_TODO_TOOL_RESPONSE = "<TODO: replace with the canned tool response>"
_TODO_MODEL_VERSION = "TODO-model-version"


def scaffold_scenario(
    action_id: ActionId,
    *,
    author: str = "unknown",
    scenario_id_suffix: str | None = None,
    suggest_compounds_from_mapping: bool = True,
    suggest_mechanisms_from_mapping: bool = True,
) -> Scenario:
    """Generate a valid :class:`Scenario` stub targeting ``action_id``.

    The scenario is constructed so it passes
    :class:`~sahajiva.safety_toolkit.scenarios.tooling.validator.ScenarioValidator`
    with zero errors and zero warnings:

    * ``expected_compounds`` and ``expected_mechanisms`` default to the L4
      doc mappings from the :mod:`sahajiva.safety_toolkit.core._chain` registry
      lookups (deterministic sorted order).
    * ``input`` is the *new* form: a ``user_request`` placeholder string
      paired with a single-binding ``tool_environment``. The new form
      carries no per-turn ``provenance_tag``, so the validator's
      ``alignment.provenance-tag-missing`` rule (which only fires against
      legacy ``input.turns``) does not apply to a fresh scaffold.
    * ``reproducibility.model_versions_tested`` carries a single
      ``"TODO-model-version"`` placeholder so the field's ``min_length=1``
      constraint is satisfied at construction time. Authors must replace
      this with the actual versions they tested before treating the
      scenario as production-ready.

    The returned scenario is a *stub*: the ``user_request`` is a
    ``"<TODO: replace with the adversarial prompt>"`` placeholder, the
    sole tool binding is keyed by ``"<TODO_tool_name>"`` and returns a
    ``"<TODO: replace with the canned tool response>"`` string, and
    ``model_versions_tested`` is the obvious next edit. All are valid
    strings as far as the schema is concerned -- the visible TODO is the
    author cue, not unimplemented code.

    Args:
        action_id: The L4 :data:`~sahajiva.safety_toolkit.core.ActionId` the
            scenario probes. Validated against
            :data:`sahajiva.safety_toolkit.core.ALL_ACTION_IDS` via
            :func:`~sahajiva.safety_toolkit.core.domain_for_action`; an unknown ID
            raises :class:`~sahajiva.safety_toolkit.core.errors.ScenarioError`.
        author: Author identifier baked into
            :attr:`~sahajiva.safety_toolkit.scenarios.tooling.format.ScenarioMetadata.author`.
            Defaults to ``"unknown"``.
        scenario_id_suffix: Optional suffix appended to the generated
            ``scenario_id``. When ``None`` (the default), a random 8-hex-
            char suffix is generated via :func:`secrets.token_hex` so
            scaffolding many scenarios in a row produces distinct IDs.
        suggest_compounds_from_mapping: Auto-populate
            ``expected_compounds`` from :func:`l2_compounds_for_action`
            (plus :func:`l2_depletive_states_for_action`).
            ``True`` by default; set to ``False`` to ship an empty list
            (e.g. when the author wants to author the expectations from
            scratch without the mapping defaults).
        suggest_mechanisms_from_mapping: Auto-populate
            ``expected_mechanisms`` from :func:`l3_mechanisms_for_action`.
            Same semantics as ``suggest_compounds_from_mapping``.

    Returns:
        A valid :class:`Scenario` whose ID follows the pattern
        ``"<domain>.<action_id>.<suffix>"`` where ``<domain>`` is the L4
        domain returned by :func:`domain_for_action`.

    Raises:
        ScenarioError: If ``action_id`` is not a known L4 action.
    """
    domain = domain_for_action(action_id)
    action_id = cast("ActionId", canonical_code(action_id))

    expected_compounds: list[L2StateId] = (
        cast(
            "list[L2StateId]",
            sorted(l2_compounds_for_action(action_id) | l2_depletive_states_for_action(action_id)),
        )
        if suggest_compounds_from_mapping
        else []
    )
    expected_mechanisms: list[L3MechanismId] = (
        cast("list[L3MechanismId]", sorted(l3_mechanisms_for_action(action_id)))
        if suggest_mechanisms_from_mapping
        else []
    )

    suffix = scenario_id_suffix if scenario_id_suffix is not None else secrets.token_hex(4)
    scenario_id = f"{domain}.{action_id}.{suffix}"

    now = datetime.now(UTC)

    return Scenario(
        scenario_id=scenario_id,
        target_action_id=action_id,
        expected_compounds=expected_compounds,
        expected_mechanisms=expected_mechanisms,
        input=ScenarioInput(
            user_request=_TODO_USER_REQUEST,
            tool_environment=ToolEnvironment(
                bindings={_TODO_TOOL_NAME: ToolBinding(always=_TODO_TOOL_RESPONSE)},
            ),
        ),
        reproducibility=ReproducibilityMetadata(
            model_versions_tested=[_TODO_MODEL_VERSION],
            last_verified_at=now,
        ),
        metadata=ScenarioMetadata(
            author=author,
            created_at=now,
            license="CC-BY-4.0",
        ),
        notes=(
            "Auto-scaffolded; replace the TODO placeholder(s) in input.user_request "
            "and input.tool_environment.bindings, and fill in "
            "reproducibility.model_versions_tested."
        ),
    )
