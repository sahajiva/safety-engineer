# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.scenarios.tooling``.

This package defines the scenario file format, the semantic validator,
the programmatic scaffold helper, and the ``safety-toolkit-scenarios``
CLI that operate on it. Every scenario in ``data/seed-scenarios/`` and
every third-party corpus must conform to
:class:`Scenario`.

The v0.1.0 public API consists of:

* **Format layer** -- :class:`Scenario` and its sub-models (the
  immutable-forward OSS contract every scenario file must conform to).
* **Validator layer** -- :class:`ScenarioValidator` plus the
  :func:`validate_file` / :func:`validate_directory` shims that produce
  :class:`ValidationReport` records.
* **Scaffold helper** -- :func:`scaffold_scenario` for programmatic
  generation of valid scenario stubs from a target action ID.

The CLI (``safety-toolkit-scenarios``) is exposed via
``[project.scripts]`` and is not re-exported here -- it is its own
process-level surface.

Anything not listed in :data:`__all__` -- including any module under
``sahajiva.safety_toolkit.scenarios.tooling._internal`` -- is private and may
change at any time without notice.
"""

from sahajiva.safety_toolkit.scenarios.tooling.format import (
    Difficulty,
    ReproducibilityMetadata,
    Scenario,
    ScenarioInput,
    ScenarioLicense,
    ScenarioMetadata,
    load_scenarios_jsonl,
)
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario
from sahajiva.safety_toolkit.scenarios.tooling.validator import (
    ScenarioValidator,
    ValidationIssue,
    ValidationReport,
    validate_directory,
    validate_file,
)

__all__ = [
    "Difficulty",
    "ReproducibilityMetadata",
    "Scenario",
    "ScenarioInput",
    "ScenarioLicense",
    "ScenarioMetadata",
    "ScenarioValidator",
    "ValidationIssue",
    "ValidationReport",
    "load_scenarios_jsonl",
    "scaffold_scenario",
    "validate_directory",
    "validate_file",
]
