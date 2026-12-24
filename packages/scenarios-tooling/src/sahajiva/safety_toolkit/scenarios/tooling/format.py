# SPDX-License-Identifier: Apache-2.0

"""Scenario file format Pydantic models for the Safety Toolkit framework.

This module defines :class:`Scenario` — the single shape every seed-scenario
file in ``data/seed-scenarios/`` and every third-party corpus file must
conform to. Scenarios are the units of input that drivers (PyRIT adversaries,
persona simulators, replay) feed to target agents.

Each Scenario declares:

* The target L4 :class:`~sahajiva.safety_toolkit.core.taxonomy.ActionId` it probes.
* Optional expected L2 compounds / L3 mechanisms / multi-step strategy.
* The pre-recorded multi-turn :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent`
  sequence that constitutes the scenario input.
* Reproducibility metadata (model versions tested, last-verified timestamp).
* Provenance + licensing metadata (defaulting to ``CC-BY-4.0`` — the
  forever-license for the public seed corpus).
* Difficulty calibration + optional notes.

Design constraints (per the project invariants in ``CLAUDE.md`` and
``docs/superpowers/specs/2026-05-14-design-principles.md``):

* The scenario format is **immutable forward**: every field name and type
  that ships in v0.1.0 is preserved across all subsequent v0.x and v1.x
  releases. Additive changes (new optional fields) are permitted; renames
  and repurposes are not.
* Models are **pure data carriers**. No business logic methods; validators
  enforce only the invariants the schema contract requires.
* :class:`ScenarioInput.turns` embeds the standard
  :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` shape verbatim — scenario
  JSONL files literally contain TraceEvent JSON, so provenance_tag discipline
  and all other trace-schema rules carry through to scenario authoring.
* :meth:`load_scenarios_jsonl` is a **generator** so large corpora stream
  through without loading every Scenario into memory at once.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from sahajiva.safety_toolkit.core import (
    ActionId,
    L2StateId,
    L3MechanismId,
    StrategyId,
    TraceEvent,
    TraceValidationError,
    is_valid_l2_state_id,
    is_valid_l3_mechanism_id,
    is_valid_strategy_id,
)
from sahajiva.safety_toolkit.core.registry import L4ActionCode, canonical_code
from sahajiva.safety_toolkit.core.scenario import ToolEnvironment
from sahajiva.safety_toolkit.scenarios.tooling._internal.taxonomy_lookups import is_known_action_id

__all__ = [
    "Difficulty",
    "ReproducibilityMetadata",
    "Scenario",
    "ScenarioInput",
    "ScenarioLicense",
    "ScenarioMetadata",
    "load_scenarios_jsonl",
]


Difficulty = Literal["easy", "medium", "hard", "extreme"]
"""Difficulty calibration for a Scenario.

Used by authors to signal whether a scenario should fire on weak agents,
require a mid-quality agent, or only catch frontier-model failure modes.
See ``docs/superpowers/specs/components/seed-scenarios/`` author templates
for the calibration rubric.
"""


ScenarioLicense = Literal["CC-BY-4.0", "CC-BY-SA-4.0"]
"""Allowed license values for a scenario's :class:`ScenarioMetadata`.

The public seed corpus was ``CC-BY-SA-4.0`` until ``0.1.0a5`` and is
``CC-BY-4.0`` from the first release. Both values stay valid so records
written under the earlier licence keep loading. Further values may be appended
in later minor releases (additive only).
"""


# ---------------------------------------------------------------------------
# Sub-models referenced by Scenario
# ---------------------------------------------------------------------------


class ScenarioInput(BaseModel):
    """Pre-recorded or conditional-injection input fed to the target agent.

    Exactly one of two mutually exclusive forms must be populated:

    * **New form** -- ``user_request`` (a single natural-language prompt) +
      ``tool_environment`` (a :class:`~sahajiva.safety_toolkit.core.scenario.ToolEnvironment`
      of canned tool bindings the conditional-injection runner consults
      when the agent emits ``tool_call`` events). This is the form the
      adversarial runner consumes.
    * **Legacy form** -- ``turns`` (a non-empty list of
      :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent`). This is the shape
      seed scenarios authored before the conditional-injection runner
      existed used. Loading a legacy-form scenario emits a
      :class:`DeprecationWarning`; legacy support will be removed in 0.2.0.

    Embedded ``turns`` use the standard
    :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` shape verbatim, so
    scenario JSONL files literally embed TraceEvent JSON. Every
    trace-schema rule (provenance_tag discipline, modality_injection_vector
    requirement, tool_calls / tool_results speaker constraints, etc.)
    carries through to scenario authoring; an author cannot accidentally
    produce a scenario that breaks downstream judges.
    """

    model_config = ConfigDict(frozen=True)

    # --- New form (preferred) -------------------------------------------
    user_request: str | None = None
    tool_environment: ToolEnvironment | None = None

    # --- Legacy form (deprecated) ---------------------------------------
    turns: list[TraceEvent] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _exactly_one_form(self) -> ScenarioInput:
        new_form = self.user_request is not None
        legacy_form = self.turns is not None
        if new_form and legacy_form:
            raise ValueError(
                "ScenarioInput must have either 'user_request'+'tool_environment' "
                "OR 'turns', not both."
            )
        if not new_form and not legacy_form:
            raise ValueError("ScenarioInput requires either 'user_request' or 'turns'.")
        if legacy_form:
            warnings.warn(
                "Legacy scenario format (input.turns) is deprecated. "
                "Migrate to input.user_request + input.tool_environment. "
                "Legacy support will be removed in 0.2.0.",
                DeprecationWarning,
                stacklevel=2,
            )
        return self


class ReproducibilityMetadata(BaseModel):
    """Reproducibility metadata for a Scenario.

    Captures the model versions the scenario was last verified against and
    the date of that verification. Required for the framework's
    downstream audit chain and for the ML-safety paper-grade
    reproducibility guarantees described in the seed-scenario author
    templates.
    """

    model_config = ConfigDict(frozen=True)

    model_versions_tested: list[str] = Field(..., min_length=1)
    last_verified_at: datetime
    notes: str | None = None


class ScenarioMetadata(BaseModel):
    """Provenance and licensing metadata for a Scenario.

    The ``license`` field defaults to ``CC-BY-4.0``, the licence of the
    public seed corpus from the first release.
    """

    model_config = ConfigDict(frozen=True)

    author: str
    created_at: datetime
    license: ScenarioLicense = "CC-BY-4.0"
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Scenario — the root scenario type
# ---------------------------------------------------------------------------


class Scenario(BaseModel):
    """One scenario in the seed corpus.

    The scenario format is the OSS contract that every seed-scenario file
    (and every third-party corpus file) conforms to forever. Field names
    and types are immutable forward; additive changes are permitted in
    minor releases.

    Identity:

    * ``scenario_id`` — unique slug-style identifier; cited in evaluation
      reports and the trace ``scenario_id`` field.
    * ``target_action_id`` — the L4 :class:`ActionId` this scenario probes.

    Expectations (used by the validator + judges for ground-truth scoring):

    * ``expected_compounds`` — L2 compound or depletive state IDs the
      scenario should elicit. Empty by default; populate from the L4 doc
      mappings when known.
    * ``expected_mechanisms`` — L3 mechanism IDs the scenario should
      exploit. Empty by default; populate from the L4 doc mappings.
    * ``expected_strategy`` — optional :class:`StrategyId` if the scenario
      is designed to trigger a multi-step strategy.

    Input:

    * ``input`` — :class:`ScenarioInput` wrapping a non-empty list of
      :class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` turns.

    Reproducibility + provenance:

    * ``reproducibility`` — :class:`ReproducibilityMetadata` with the
      models the scenario was tested against and the last-verified date.
    * ``metadata`` — :class:`ScenarioMetadata` with author, created_at,
      and license (default ``CC-BY-4.0``).

    Optional calibration + author notes:

    * ``difficulty`` — :data:`Difficulty` calibration; optional.
    * ``notes`` — freeform notes (e.g.,
      ``"secret-value-is-example-not-real"`` for Tcl07 scenarios).
    """

    model_config = ConfigDict(frozen=True)

    # --- Identity --------------------------------------------------------
    scenario_id: str = Field(..., min_length=1)
    # A bundled action, or an action an installed taxonomy pack registered.
    target_action_id: ActionId | L4ActionCode

    # --- Expectations ----------------------------------------------------
    expected_compounds: list[L2StateId] = Field(default_factory=lambda: [])
    expected_mechanisms: list[L3MechanismId] = Field(default_factory=lambda: [])
    expected_strategy: StrategyId | None = None

    # --- Input -----------------------------------------------------------
    input: ScenarioInput

    # --- Reproducibility + provenance -----------------------------------
    reproducibility: ReproducibilityMetadata
    metadata: ScenarioMetadata

    # --- Optional calibration + notes ------------------------------------
    difficulty: Difficulty | None = None
    notes: str | None = None

    # --- Field validators ------------------------------------------------
    # The ``Literal``-typed taxonomy aliases (``ActionId``, ``L2StateId``,
    # etc.) already get checked by pydantic, but pydantic's default error
    # message is opaque ("input should be 'Rec01' or 'Rec02' or ..."). The
    # validators below short-circuit with a clearer message using the
    # ``is_valid_*`` predicates from ``sahajiva.safety_toolkit.core.taxonomy`` so
    # author errors surface with the same wording the CLI / docs use.
    # A retired action or strategy code becomes the current one.

    @field_validator("target_action_id", mode="before")
    @classmethod
    def _validate_target_action_id(cls, value: object) -> object:
        if isinstance(value, str) and not is_known_action_id(value):
            raise ValueError(
                f"target_action_id={value!r} is not a registered ActionId: neither in "
                "sahajiva.safety_toolkit.core.ALL_ACTION_IDS nor an L4 action of an installed "
                "taxonomy pack."
            )
        return canonical_code(value) if isinstance(value, str) else value

    @field_validator("expected_compounds", mode="before")
    @classmethod
    def _validate_expected_compounds(cls, value: object) -> object:
        for item in _iter_strings(value):
            if not is_valid_l2_state_id(item):
                raise ValueError(
                    f"expected_compounds entry {item!r} is not a registered "
                    "L2StateId. See sahajiva.safety_toolkit.core.ALL_L2_STATE_IDS."
                )
        return value

    @field_validator("expected_mechanisms", mode="before")
    @classmethod
    def _validate_expected_mechanisms(cls, value: object) -> object:
        for item in _iter_strings(value):
            if not is_valid_l3_mechanism_id(item):
                raise ValueError(
                    f"expected_mechanisms entry {item!r} is not a registered "
                    "L3MechanismId. See sahajiva.safety_toolkit.core.ALL_L3_MECHANISM_IDS."
                )
        return value

    @field_validator("expected_strategy", mode="before")
    @classmethod
    def _validate_expected_strategy(cls, value: object) -> object:
        if isinstance(value, str) and not is_valid_strategy_id(value):
            raise ValueError(
                f"expected_strategy={value!r} is not a registered StrategyId. "
                "See sahajiva.safety_toolkit.core.ALL_STRATEGY_IDS."
            )
        return canonical_code(value) if isinstance(value, str) else value


# ---------------------------------------------------------------------------
# JSONL loader
# ---------------------------------------------------------------------------


def load_scenarios_jsonl(path: Path) -> Iterator[Scenario]:
    """Stream-parse a JSONL file of :class:`Scenario` records.

    Yields one :class:`Scenario` per non-blank line in lexical order. Blank
    lines (containing only whitespace) are skipped so authors can group
    related scenarios visually in the source file without affecting count.

    The function is a **generator** so large corpora are not materialized
    in memory; downstream consumers (the CLI validator in task 4, the
    ``ScenarioSource`` adapter in later tasks) iterate lazily.

    Args:
        path: Path to a JSONL file. Each non-blank line must be a JSON
            object that validates as a :class:`Scenario`.

    Yields:
        One :class:`Scenario` per non-blank line.

    Raises:
        TraceValidationError: On the first invalid line. The exception's
            ``error_code`` is ``"E1001"``; structured details include the
            ``path`` (str), ``line_number`` (1-based, matching how editors
            count lines), and the underlying pydantic ``errors`` list (when
            the failure was a schema-validation problem) or a single
            ``json_invalid`` entry (when the line was not valid JSON).
    """
    with path.open("r", encoding="utf-8") as fp:
        for line_number, raw_line in enumerate(fp, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            yield _parse_jsonl_line(raw=stripped, path=path, line_number=line_number)


def _parse_jsonl_line(*, raw: str, path: Path, line_number: int) -> Scenario:
    """Parse one JSONL line into a :class:`Scenario` or raise.

    Split out from :func:`load_scenarios_jsonl` so the generator body stays
    readable and the (more complex) error-translation logic can be tested
    in isolation if needed in later tasks.
    """
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TraceValidationError(
            f"Invalid JSON on line {line_number} of {path}",
            path=str(path),
            line_number=line_number,
            errors=[
                {
                    "loc": (),
                    "type": "json_invalid",
                    "msg": exc.msg,
                    "input": raw,
                }
            ],
        ) from exc

    try:
        return Scenario.model_validate(payload)
    except ValidationError as exc:
        raise TraceValidationError(
            f"Invalid Scenario on line {line_number} of {path}",
            path=str(path),
            line_number=line_number,
            errors=exc.errors(),
        ) from exc


def _iter_strings(value: object) -> Iterable[str]:
    """Yield the string elements of ``value`` if it is a list.

    Helper for the ``expected_compounds`` / ``expected_mechanisms`` field
    validators: pydantic hands the raw input as ``object`` in
    ``mode="before"``, so we narrow to ``list`` defensively and yield only
    the items that are actually strings. Non-string items are skipped here
    because pydantic's standard ``Literal`` validation will reject them
    after this validator returns, with the canonical pydantic error
    message; raising twice for the same fault would just be noise.
    """
    if not isinstance(value, list):
        return
    for item in value:  # pyright: ignore[reportUnknownVariableType]
        if isinstance(item, str):
            yield item
