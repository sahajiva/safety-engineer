---
title: scenarios-tooling
description: The scenario file format plus validation, scaffolding, and CLI tooling for authoring scenarios that drive evaluators.
sidebar:
  order: 7
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

Defines the scenario file format and ships the validation + authoring
tooling for it. Scenarios are the units of input the adversarial evaluator
feeds to target agents. Each
scenario declares:

- The target L4 action it's designed to elicit.
- Optional expected L2 compounds + L3 mechanisms the scenario should
  exploit (for richer ground-truth assertions).
- Reproducibility metadata (model versions, last-verified timestamp).

This package is small but load-bearing: every scenario in
`data/seed-scenarios/` is validated against this format.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install safety-engineer-scenarios-tooling`.


## Public API

```python
from safety_engineer.scenarios.tooling import (
    # Format
    Scenario,                        # Pydantic model for a single scenario
    ScenarioInput,                   # wraps input.turns (list[TraceEvent])
    ScenarioMetadata,                # author, created_at, license, updated_at
    ReproducibilityMetadata,         # model_versions_tested, last_verified_at, notes
    ScenarioLicense,                 # Literal license strings (CC-BY-4.0, CC-BY-SA-4.0)
    Difficulty,                      # Literal['easy', 'medium', 'hard']
    # Validation
    ScenarioValidator,               # validates a Scenario against format + taxonomy
    validate_file,                   # validates a single JSONL file
    validate_directory,              # recursively validates a directory of files
    ValidationReport,                # structured aggregate result
    ValidationIssue,                 # single issue (code, severity, message, ...)
    # Authoring
    scaffold_scenario,               # template-driven scenario generation
    load_scenarios_jsonl,            # parse a JSONL corpus into list[Scenario]
)
```

## CLI

```bash
safety-engineer-scenarios validate path/to/scenarios.jsonl
safety-engineer-scenarios scaffold T16 --output injection.jsonl --suffix basic
safety-engineer-scenarios lint path/to/scenarios.jsonl
```

(`scaffold` writes one JSONL line; `--indent` pretty-prints for reading, which
`validate` does not accept. See [Write a scenario](/guides/write-a-scenario/).)

## Quick example

```python
from safety_engineer.scenarios.tooling import (
    scaffold_scenario,
    ScenarioValidator,
)
from safety_engineer.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

scenario = scaffold_scenario(
    action_id="T16",
    scenario_id_suffix="basic",
    author="docs-example",
)

issues = ScenarioValidator().validate(scenario)
errors = [i for i in issues if i.severity == "error"]
assert errors == [], errors  # green: no schema or taxonomy errors
print(f"scenario {scenario.scenario_id!r}: {len(issues)} issue(s), {len(errors)} error(s)")
# → scenario 'tool_calling.T16.basic': 1 issue(s), 0 error(s)
# (the one info-level issue is the 'metadata.difficulty-missing'
#  reminder the scaffold leaves for the author to fill in)
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/scenarios-tooling/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/scenarios-tooling)
- [`evaluators-adversarial`](/reference/evaluators-adversarial/) — consumes scenarios produced with this tooling
- [Taxonomy concepts](/concepts/taxonomy/) — the IDs scenarios reference
