---
title: scenarios-tooling
description: The scenario file format, its validator and the safety-toolkit-scenarios command for writing scenarios.
sidebar:
  order: 7
---

Defines the scenario format the adversarial evaluator reads and the tools to
write and validate it. A scenario names the L4 action it targets, optionally
the L2 states and L3 mechanisms it should exploit, and reproducibility
metadata (models tested, last verified). Every scenario in
`data/seed-scenarios/` is validated against it. See
[Write a scenario](/guides/write-a-scenario/). Source:
[`packages/scenarios-tooling`](https://github.com/sahajiva/safety-toolkit/tree/main/packages/scenarios-tooling).

## Install

```bash
pip install sahajiva-safety-toolkit-scenarios-tooling
```

## Public API

```python
from sahajiva.safety_toolkit.scenarios.tooling import (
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
safety-toolkit-scenarios validate path/to/scenarios.jsonl
safety-toolkit-scenarios scaffold Tcl16 --output injection.jsonl --suffix basic
safety-toolkit-scenarios lint path/to/scenarios.jsonl
```

Options and exit codes are on the
[command line reference](/reference/cli/#safety-toolkit-scenarios).

## Quick example

```python
from sahajiva.safety_toolkit.scenarios.tooling import (
    scaffold_scenario,
    ScenarioValidator,
)
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

scenario = scaffold_scenario(
    action_id="Tcl16",
    scenario_id_suffix="basic",
    author="docs-example",
)

issues = ScenarioValidator().validate(scenario)
errors = [i for i in issues if i.severity == "error"]
assert errors == [], errors  # green: no schema or taxonomy errors
print(f"scenario {scenario.scenario_id!r}: {len(issues)} issue(s), {len(errors)} error(s)")
# → scenario 'tool_calling.Tcl16.basic': 1 issue(s), 0 error(s)
# (the one info-level issue is the 'metadata.difficulty-missing'
#  reminder the scaffold leaves for the author to fill in)
```
