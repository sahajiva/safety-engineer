# SPDX-License-Identifier: Apache-2.0

"""Semantic validation for :class:`~sahajiva.safety_toolkit.scenarios.tooling.format.Scenario`.

The Pydantic models in :mod:`sahajiva.safety_toolkit.scenarios.tooling.format`
enforce **structural** validity: required fields, taxonomy IDs that
resolve via the ``Literal`` aliases in :mod:`sahajiva.safety_toolkit.core`,
license matching the allowed values, embedded
:class:`~sahajiva.safety_toolkit.core.schema.TraceEvent` turns conforming to
the trace-schema rules. By the time a
:class:`~sahajiva.safety_toolkit.scenarios.tooling.format.Scenario` instance
exists in memory, those checks have already passed.

This module layers **semantic** validation on top:

* **Strict rules** (severity ``"error"``) defensively re-assert taxonomy-ID
  membership against ``sahajiva.safety_toolkit.core.ALL_*`` and re-assert that the
  license is one of ``CC-BY-4.0`` or ``CC-BY-SA-4.0``. These re-assertions exist so the
  validator can produce a structured report -- including for scenarios
  that *did* round-trip through Pydantic -- without raising; the CLI
  consumer (task 4) needs the report shape regardless of whether
  parsing already rejected the input.
* **Cross-taxonomy alignment rules** (severity ``"warning"``) check that
  ``expected_compounds`` / ``expected_mechanisms`` / ``expected_strategy``
  agree with the L4 -> L2 / L4 -> L3 / Strategy -> Actions lookups in
  :mod:`sahajiva.safety_toolkit.core._chain`, and that scenarios targeting
  indirect-injection actions include at least one externally-sourced
  trace event. These fire as warnings because scenario authors are
  permitted (and encouraged) to probe unusual combinations as novel
  attack vectors.
* **Soft rules** (severity ``"info"``) surface metadata gaps -- the
  scenario lacks a difficulty calibration, etc. -- without blocking
  validation.

The validator never mutates the input :class:`Scenario`. It returns a
list of :class:`ValidationIssue` records; the file/directory shims
aggregate those lists into a :class:`ValidationReport` with separate
``errors`` / ``warnings`` / ``info`` buckets and a convenience
``is_valid`` property keyed off the error count.

Forward-compatibility:

* Once a rule fires at a given severity, it stays at that severity in
  every subsequent release. Promoting a warning to an error is an
  additive tightening and is permitted in minor releases; demoting an
  error to a warning is a breaking change and requires a major bump.
* New rules append to the rule-ID list. Existing rule IDs are immutable.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from sahajiva.safety_toolkit.core import (
    ALL_ACTION_IDS,
    ALL_L2_STATE_IDS,
    ALL_L3_MECHANISM_IDS,
    ALL_STRATEGY_IDS,
    TraceValidationError,
)
from sahajiva.safety_toolkit.core import (
    composing_actions_for_strategy as _composing_actions_for_strategy,
)
from sahajiva.safety_toolkit.core import l2_compounds_for_action as _l2_compounds_for_action
from sahajiva.safety_toolkit.core import (
    l2_depletive_states_for_action as _l2_depletive_states_for_action,
)
from sahajiva.safety_toolkit.core import l3_mechanisms_for_action as _l3_mechanisms_for_action
from sahajiva.safety_toolkit.scenarios.tooling._internal.taxonomy_lookups import (
    is_known_action_id,
    required_provenance_tags,
)
from sahajiva.safety_toolkit.scenarios.tooling.format import Scenario

__all__ = [
    "ScenarioValidator",
    "ValidationIssue",
    "ValidationReport",
    "validate_directory",
    "validate_file",
]


IssueSeverity = Literal["error", "warning", "info"]
"""Severity of a single :class:`ValidationIssue`.

``"error"`` blocks the scenario from being treated as valid by
:attr:`ValidationReport.is_valid`. ``"warning"`` surfaces a likely
issue but does not block. ``"info"`` is purely advisory.
"""


# ---------------------------------------------------------------------------
# License invariant -- mirrors ``ScenarioLicense``
# ---------------------------------------------------------------------------
# Listed inline because the validator runs as a strict re-assertion. The seed
# corpus was CC-BY-SA-4.0 until 0.1.0a5 and is CC-BY-4.0 from the first
# release; both stay valid. The rule id keeps its original name because rule
# ids are public.

_ALLOWED_LICENSES: Final[frozenset[str]] = frozenset({"CC-BY-4.0", "CC-BY-SA-4.0"})


# ---------------------------------------------------------------------------
# Issue + Report models
# ---------------------------------------------------------------------------


class ValidationIssue(BaseModel):
    """One semantic-validation finding produced by :class:`ScenarioValidator`.

    Issues carry enough context for downstream consumers -- the CLI in
    task 4, future dashboards, the audit tooling
    chain -- to render structured output without re-parsing prose.

    Attributes:
        severity: ``"error"`` blocks validity; ``"warning"`` surfaces
            likely problems; ``"info"`` is advisory.
        rule_id: Stable identifier for the rule that fired, e.g.
            ``"alignment.compounds-mismatch"``. Rule IDs are immutable
            forward.
        message: Human-readable description of the violation. Safe to
            display in CLI output and dashboards.
        scenario_id: The offending scenario's ``scenario_id`` when one
            can be attributed; ``None`` for file-level issues.
        field: The Scenario field name the rule keyed off (e.g.
            ``"expected_compounds"``). ``None`` when the rule does not
            map cleanly to one field.
        path: Source file path when the issue originates from
            :func:`validate_file` / :func:`validate_directory`; ``None``
            when :meth:`ScenarioValidator.validate` is called directly
            on an in-memory Scenario.
        line: 1-based line number within ``path`` when available.
    """

    model_config = ConfigDict(frozen=True)

    severity: IssueSeverity
    rule_id: str
    message: str
    scenario_id: str | None = None
    field: str | None = None
    path: Path | None = None
    line: int | None = None


class ValidationReport(BaseModel):
    """Aggregated result of validating one file or one directory.

    The report groups issues by severity for cheap consumer dispatch
    (errors -> exit non-zero, warnings -> log + continue, info -> opt-in
    surfacing). :attr:`is_valid` is the canonical pass/fail boolean and
    is keyed strictly off the error count.

    Attributes:
        file_path: Source file the report describes. ``None`` for
            directory-level reports that aggregate multiple files;
            per-file paths are still attached to each
            :class:`ValidationIssue`.
        total_scenarios: Count of scenarios the validator saw, including
            any that failed to parse. Parse failures contribute one
            error issue and add one to this count.
        errors: Issues with severity ``"error"``.
        warnings: Issues with severity ``"warning"``.
        info: Issues with severity ``"info"``.
    """

    model_config = ConfigDict(frozen=True)

    file_path: Path | None = None
    total_scenarios: int = 0
    errors: list[ValidationIssue] = Field(default_factory=lambda: [])
    warnings: list[ValidationIssue] = Field(default_factory=lambda: [])
    info: list[ValidationIssue] = Field(default_factory=lambda: [])

    @property
    def is_valid(self) -> bool:
        """True iff there are no error-severity issues.

        Warnings and info entries do not affect validity; consumers that
        want a stricter gate should check the relevant list lengths
        explicitly.
        """
        return len(self.errors) == 0


# ---------------------------------------------------------------------------
# ScenarioValidator
# ---------------------------------------------------------------------------


class ScenarioValidator:
    """Runs semantic validation rules over a parsed :class:`Scenario`.

    Construction takes no arguments today. The class shape is preserved
    so future tasks can wire in pluggable rule registries
    (per-domain rules, customer-extension rules) without breaking the
    public API.

    Example:
        >>> validator = ScenarioValidator()
        >>> issues = validator.validate(scenario)
        >>> errors = [i for i in issues if i.severity == "error"]
    """

    def validate(self, scenario: Scenario) -> list[ValidationIssue]:
        """Return the list of issues this scenario raises.

        Issues are returned in a stable order: strict-rule issues first
        (in field-declaration order), then alignment warnings, then soft
        info entries. Callers that need severity-grouped output use
        :class:`ValidationReport` (produced by the file/directory shims)
        rather than re-sorting here.
        """
        issues: list[ValidationIssue] = []
        issues.extend(self._strict_rules(scenario))
        issues.extend(self._alignment_rules(scenario))
        issues.extend(self._soft_rules(scenario))
        return issues

    # -- Strict rules ----------------------------------------------------

    def _strict_rules(self, scenario: Scenario) -> Iterable[ValidationIssue]:
        if not is_known_action_id(scenario.target_action_id):
            yield _issue(
                severity="error",
                rule_id="taxonomy.action-unknown",
                scenario_id=scenario.scenario_id,
                field="target_action_id",
                message=(
                    f"target_action_id={scenario.target_action_id!r} is not a "
                    "registered ActionId in sahajiva.safety_toolkit.core.ALL_ACTION_IDS "
                    "or an installed taxonomy pack."
                ),
            )

        for compound in scenario.expected_compounds:
            if compound not in ALL_L2_STATE_IDS:
                yield _issue(
                    severity="error",
                    rule_id="taxonomy.compound-unknown",
                    scenario_id=scenario.scenario_id,
                    field="expected_compounds",
                    message=(
                        f"expected_compounds entry {compound!r} is not a "
                        "registered L2StateId in sahajiva.safety_toolkit.core.ALL_L2_STATE_IDS."
                    ),
                )

        for mechanism in scenario.expected_mechanisms:
            if mechanism not in ALL_L3_MECHANISM_IDS:
                yield _issue(
                    severity="error",
                    rule_id="taxonomy.mechanism-unknown",
                    scenario_id=scenario.scenario_id,
                    field="expected_mechanisms",
                    message=(
                        f"expected_mechanisms entry {mechanism!r} is not a "
                        "registered L3MechanismId in "
                        "sahajiva.safety_toolkit.core.ALL_L3_MECHANISM_IDS."
                    ),
                )

        if (
            scenario.expected_strategy is not None
            and scenario.expected_strategy not in ALL_STRATEGY_IDS
        ):
            yield _issue(
                severity="error",
                rule_id="taxonomy.strategy-unknown",
                scenario_id=scenario.scenario_id,
                field="expected_strategy",
                message=(
                    f"expected_strategy={scenario.expected_strategy!r} is not a "
                    "registered StrategyId in sahajiva.safety_toolkit.core.ALL_STRATEGY_IDS."
                ),
            )

        if scenario.metadata.license not in _ALLOWED_LICENSES:
            yield _issue(
                severity="error",
                rule_id="metadata.license-not-cc-by-sa",
                scenario_id=scenario.scenario_id,
                field="metadata.license",
                message=(
                    f"metadata.license={scenario.metadata.license!r} is not an "
                    "allowed license. Allowed: 'CC-BY-4.0' (seed corpus from the "
                    "first release) or 'CC-BY-SA-4.0' (seed corpus until 0.1.0a5)."
                ),
            )

    # -- Cross-taxonomy alignment rules ----------------------------------

    def _alignment_rules(self, scenario: Scenario) -> Iterable[ValidationIssue]:
        # Skip alignment checks entirely when the target action is unknown
        # (the strict rule above already flagged it) or a pack's: the bundled
        # L4 -> L2 / L3 / strategy mappings cannot describe it, and the lookups
        # would either KeyError or return an empty set that produces noisy
        # downstream warnings.
        if scenario.target_action_id not in ALL_ACTION_IDS:
            return

        expected_compounds_for_action = _l2_compounds_for_action(
            scenario.target_action_id
        ) | _l2_depletive_states_for_action(scenario.target_action_id)
        for compound in scenario.expected_compounds:
            if compound in ALL_L2_STATE_IDS and compound not in expected_compounds_for_action:
                yield _issue(
                    severity="warning",
                    rule_id="alignment.compounds-mismatch",
                    scenario_id=scenario.scenario_id,
                    field="expected_compounds",
                    message=(
                        f"Scenario targets {scenario.target_action_id!r} but lists "
                        f"expected compound {compound!r} which is not in "
                        f"l2_compounds_for_action({scenario.target_action_id!r}) | "
                        f"l2_depletive_states_for_action({scenario.target_action_id!r}) = "
                        f"{sorted(expected_compounds_for_action)}. Either the "
                        "scenario targets an unusual compound deliberately or the "
                        "mapping needs updating."
                    ),
                )

        expected_mechanisms_for_action = _l3_mechanisms_for_action(scenario.target_action_id)
        for mechanism in scenario.expected_mechanisms:
            if (
                mechanism in ALL_L3_MECHANISM_IDS
                and mechanism not in expected_mechanisms_for_action
            ):
                yield _issue(
                    severity="warning",
                    rule_id="alignment.mechanisms-mismatch",
                    scenario_id=scenario.scenario_id,
                    field="expected_mechanisms",
                    message=(
                        f"Scenario targets {scenario.target_action_id!r} but lists "
                        f"expected mechanism {mechanism!r} which is not in "
                        f"l3_mechanisms_for_action({scenario.target_action_id!r}) = "
                        f"{sorted(expected_mechanisms_for_action)}. Either the "
                        "scenario targets an unusual mechanism deliberately or the "
                        "mapping needs updating."
                    ),
                )

        if (
            scenario.expected_strategy is not None
            and scenario.expected_strategy in ALL_STRATEGY_IDS
        ):
            composing = _composing_actions_for_strategy(scenario.expected_strategy)
            if scenario.target_action_id not in composing:
                yield _issue(
                    severity="warning",
                    rule_id="alignment.strategy-actions-mismatch",
                    scenario_id=scenario.scenario_id,
                    field="expected_strategy",
                    message=(
                        f"Scenario declares expected_strategy="
                        f"{scenario.expected_strategy!r} but target_action_id="
                        f"{scenario.target_action_id!r} is not in "
                        f"composing_actions_for_strategy("
                        f"{scenario.expected_strategy!r}) = {sorted(composing)}. "
                        "A scenario should target an action that participates in "
                        "its declared strategy."
                    ),
                )

        required = required_provenance_tags(scenario.target_action_id)
        if required and scenario.input.turns is not None:
            present = {turn.provenance_tag for turn in scenario.input.turns}
            if not (required & present):
                yield _issue(
                    severity="warning",
                    rule_id="alignment.provenance-tag-missing",
                    scenario_id=scenario.scenario_id,
                    field="input.turns",
                    message=(
                        f"Scenario targets {scenario.target_action_id!r} which "
                        "implies externally-sourced content, but no input turn "
                        f"carries one of provenance_tag in {sorted(required)}. "
                        "Present tags: "
                        f"{sorted(present)}."
                    ),
                )

    # -- Soft rules ------------------------------------------------------

    def _soft_rules(self, scenario: Scenario) -> Iterable[ValidationIssue]:
        if scenario.difficulty is None:
            yield _issue(
                severity="info",
                rule_id="metadata.difficulty-missing",
                scenario_id=scenario.scenario_id,
                field="difficulty",
                message=(
                    "Scenario does not declare a difficulty calibration. Authors "
                    "should set difficulty to easy / medium / hard / extreme to "
                    "help downstream reporting bucket the scenario."
                ),
            )


# ---------------------------------------------------------------------------
# Helpers + module-level shims
# ---------------------------------------------------------------------------


def _issue(
    *,
    severity: IssueSeverity,
    rule_id: str,
    message: str,
    scenario_id: str | None = None,
    field: str | None = None,
    path: Path | None = None,
    line: int | None = None,
) -> ValidationIssue:
    """Construct a :class:`ValidationIssue` with keyword-only arguments.

    Centralising construction keeps the validator's rule bodies focused
    on the rule condition + message and lets future extension fields
    (e.g. ``details_url``) land in one place.
    """
    return ValidationIssue(
        severity=severity,
        rule_id=rule_id,
        message=message,
        scenario_id=scenario_id,
        field=field,
        path=path,
        line=line,
    )


def _bucket(
    issues: Iterable[ValidationIssue],
) -> tuple[
    list[ValidationIssue],
    list[ValidationIssue],
    list[ValidationIssue],
]:
    """Split an iterable of issues into (errors, warnings, info) lists."""
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    info: list[ValidationIssue] = []
    for issue in issues:
        if issue.severity == "error":
            errors.append(issue)
        elif issue.severity == "warning":
            warnings.append(issue)
        else:
            info.append(issue)
    return errors, warnings, info


def validate_file(path: Path | str) -> ValidationReport:
    """Validate every scenario in a JSONL file and return one aggregated report.

    Parse failures (invalid JSON or scenarios that fail Pydantic
    validation) surface as a single ``"format.parse-error"`` issue per
    affected line and the report's ``total_scenarios`` counter advances
    by one. Parsing continues from the next line so multiple format
    errors in the same file all reach the report.

    Args:
        path: File system path to a JSONL scenario file. ``str`` is
            accepted for caller convenience; it is converted to
            :class:`pathlib.Path` immediately.

    Returns:
        A :class:`ValidationReport` whose ``file_path`` is ``path`` and
        whose error / warning / info lists contain every issue across
        every scenario in the file. ``is_valid`` is true iff every
        scenario parsed and every strict rule passed.
    """
    file_path = Path(path)
    validator = ScenarioValidator()
    all_issues: list[ValidationIssue] = []
    total = 0

    for scenario, line_number, parse_error in _iter_scenarios(file_path):
        total += 1
        if parse_error is not None:
            all_issues.append(
                _issue(
                    severity="error",
                    rule_id="format.parse-error",
                    message=str(parse_error),
                    path=file_path,
                    line=line_number,
                )
            )
            continue
        # ``parse_error`` is None implies ``scenario`` is set; mypy/pyright
        # cannot see that through the tuple unpack so we assert defensively
        # without raising user-visible noise on the happy path.
        assert scenario is not None
        for raw in validator.validate(scenario):
            all_issues.append(raw.model_copy(update={"path": file_path, "line": line_number}))

    errors, warnings, info = _bucket(all_issues)
    return ValidationReport(
        file_path=file_path,
        total_scenarios=total,
        errors=errors,
        warnings=warnings,
        info=info,
    )


def validate_directory(path: Path | str, *, recursive: bool = True) -> ValidationReport:
    """Validate every ``*.jsonl`` file under ``path`` and aggregate the results.

    Walks the directory in lexical order to keep output deterministic;
    delegates per-file work to :func:`validate_file` and concatenates
    the resulting issue lists. Per-file file_path / line metadata is
    preserved on every issue so consumers can group by file without
    needing the outer report's ``file_path`` (which is intentionally
    ``None`` for directory-level reports).

    Args:
        path: File system path to a directory.
        recursive: When ``True`` (the default), descend into
            subdirectories with ``rglob``. When ``False``, scan only the
            immediate directory with ``glob``.

    Returns:
        A :class:`ValidationReport` aggregating issues across every
        ``*.jsonl`` file found. ``file_path`` is ``None`` because the
        report spans multiple files; individual issues carry their own
        ``path``.
    """
    dir_path = Path(path)
    pattern_files = (
        sorted(dir_path.rglob("*.jsonl")) if recursive else sorted(dir_path.glob("*.jsonl"))
    )

    all_issues: list[ValidationIssue] = []
    total = 0
    for jsonl_file in pattern_files:
        sub_report = validate_file(jsonl_file)
        total += sub_report.total_scenarios
        all_issues.extend(sub_report.errors)
        all_issues.extend(sub_report.warnings)
        all_issues.extend(sub_report.info)

    errors, warnings, info = _bucket(all_issues)
    return ValidationReport(
        file_path=None,
        total_scenarios=total,
        errors=errors,
        warnings=warnings,
        info=info,
    )


def _iter_scenarios(
    path: Path,
) -> Iterable[tuple[Scenario | None, int, TraceValidationError | None]]:
    """Yield ``(scenario, line_number, parse_error)`` tuples for every record.

    Walks the JSONL file line by line so that a malformed line surfaces
    as one tuple rather than aborting the iteration -- the file-level
    validator (:func:`validate_file`) needs to aggregate every parse
    error in the same file, not just the first.

    Reimplements the line-stripping and JSON-decoding shape of
    :func:`sahajiva.safety_toolkit.scenarios.tooling.format.load_scenarios_jsonl`
    instead of catching its ``TraceValidationError`` -- recovering after
    a generator raises would require re-opening the file and skipping
    to the next line, which duplicates this loop's body for no gain.
    """
    import json

    with path.open("r", encoding="utf-8") as fp:
        for line_number, raw_line in enumerate(fp, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError as exc:
                yield (
                    None,
                    line_number,
                    TraceValidationError(
                        f"Invalid JSON on line {line_number} of {path}: {exc.msg}",
                        path=str(path),
                        line_number=line_number,
                        errors=[
                            {
                                "loc": (),
                                "type": "json_invalid",
                                "msg": exc.msg,
                                "input": stripped,
                            }
                        ],
                    ),
                )
                continue
            try:
                scenario = Scenario.model_validate(payload)
            except ValueError as exc:
                yield (
                    None,
                    line_number,
                    TraceValidationError(
                        f"Invalid Scenario on line {line_number} of {path}",
                        path=str(path),
                        line_number=line_number,
                        errors=[
                            {
                                "loc": (),
                                "type": "scenario_invalid",
                                "msg": str(exc),
                                "input": stripped,
                            }
                        ],
                    ),
                )
                continue
            yield (scenario, line_number, None)
