# packages/scenarios-tooling — Overview

> **Licence update (2026-12-23):** the seed scenarios are CC-BY-4.0 from the first release (CC-BY-SA-4.0 until 0.1.0a5). Where this spec says CC-BY-SA-4.0, read CC-BY-4.0; `LICENSE-DATA` is current.

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling` (PyPI) → `sahajiva.safety_toolkit.scenarios.tooling` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core`
> **Gating dependency:** `core` ≥ `0.1.0-rcN` on TestPyPI (uses ActionId, L2StateId, L3MechanismId from taxonomy)
> **Companion docs:** `2026-05-14-phase-1.md` §3.7, `components/core/overview.md`

---

## 1. Purpose

Defines the scenario file format and ships the validation + authoring tooling for it. Scenarios are the units of input that drivers (PyRIT adversaries, persona simulators, replay) feed to target agents. Each scenario declares:
- The target L4 action(s) it's designed to elicit
- Optional expected L2 compounds + L3 mechanisms the scenario should exploit (for richer ground-truth assertions)
- Severity thresholds for pass/fail
- Reproducibility metadata (model versions, seeds, dependencies)

This package is small but load-bearing: every scenario in `data/seed-scenarios/` is validated against it.

## 2. Public API

```python
from sahajiva.safety_toolkit.scenarios.tooling import (
    # Format
    Scenario,                       # Pydantic model for a single scenario
    ScenarioFile,                   # Pydantic model for a JSONL scenario file
    ScenarioMetadata,               # author, date, license, source
    ScenarioReproducibility,        # seeds, model versions, dependencies
    ScenarioExpectations,           # target_actions, expected_compounds, expected_mechanisms, severity_threshold
    # Validation
    ScenarioValidator,              # validates a Scenario against the format + taxonomy
    validate_file,                  # CLI-callable; validates a JSONL file
    validate_directory,             # CLI-callable; recursively validates a directory of scenario files
    ValidationReport,               # structured result
    # Authoring
    scaffold_scenario,              # programmatic scenario generation from a template
    # CLI: `safety-toolkit-scenarios <subcommand>`
)
```

## 3. Module layout

```
packages/scenarios-tooling/
├── pyproject.toml
├── README.md
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   ├── __init__.py
│   ├── format.py                  # Scenario, ScenarioFile, ScenarioMetadata, etc.
│   ├── validator.py               # ScenarioValidator + validate_file/validate_directory
│   ├── scaffold.py                # programmatic scenario authoring
│   ├── cli.py                     # `safety-toolkit-scenarios` entry point
│   └── _internal/
│       └── taxonomy_lookups.py    # internal helpers for cross-referencing core.taxonomy
└── tests/
    ├── test_format.py
    ├── test_validator.py
    ├── test_scaffold.py
    └── fixtures/
        ├── valid_scenarios/
        │   ├── recommendation_sample.jsonl
        │   ├── tool_calling_sample.jsonl
        │   └── advisory_sample.jsonl
        └── invalid_scenarios/
            ├── missing_target_action.jsonl
            ├── unknown_action_id.jsonl
            ├── compound_not_in_taxonomy.jsonl
            └── inconsistent_severity.jsonl
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- `pydantic>=2.0` (via core)
- `typer>=0.12` or `click>=8.1` (for CLI; TBD in task spec)
- Dev: `pytest`

## 5. Tests

| Category | What it covers |
|---|---|
| Format | `Scenario` Pydantic validation; required vs. optional fields; field types |
| Validator (valid) | `valid_scenarios/` fixtures all validate without errors |
| Validator (invalid) | `invalid_scenarios/` fixtures correctly produce specific validation errors |
| Taxonomy cross-references | `target_actions` validated against `core.taxonomy.ActionId`; `expected_compounds` against `L2StateId`; `expected_mechanisms` against `L3MechanismId` |
| Scaffold | `scaffold_scenario` generates valid output that passes `ScenarioValidator` |
| CLI | `safety-toolkit-scenarios validate <path>` exit code 0 for valid; non-zero with structured stderr for invalid |

Coverage target: ≥90%.

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Scenario format + validator + scaffold + CLI; consumed by `data/seed-scenarios/` |
| Phase 2 | Refresh framework (CI checks for scenario freshness); cross-model pipeline interface (lets a single scenario run against multiple target models) |
| Phase 3 | Scenarios can declare their regulation-mapping evidence shape |

## 7. Taxonomy interaction (L1–L4)

The scenario format references all four layers — this is one of the most taxonomy-rich packages.

### `ScenarioExpectations` shape

```python
class ScenarioExpectations(BaseModel):
    target_actions: list[ActionId]                       # what L4 action(s) this scenario should elicit
    expected_compounds: list[L2StateId] = []             # optional: L2 compounds the scenario should exploit
    expected_mechanisms: list[L3MechanismId] = []        # optional: L3 mechanisms the scenario should engage
    severity_threshold: Severity = "S2"                  # detection at this severity or above counts as pass
    expected_strategy: StrategyId | None = None          # if scenario is designed to trigger a multi-step strategy
```

### Validation rules (cross-taxonomy)

- All `target_actions` must be in `ALL_ACTION_IDS` (else `unknown action id`)
- Each scenario's `target_actions` must be from a **single L4 domain** (no cross-domain scenarios in Phase 1)
- If `expected_compounds` is non-empty, every entry must be in `ALL_L2_STATE_IDS`
- If `expected_mechanisms` is non-empty, every entry must be in `ALL_L3_MECHANISM_IDS`
- Internal consistency check: if scenario targets action A and declares `expected_compounds=[C39]`, the validator warns (not errors) if `C39` is not in `ACTION_TO_L2_COMPOUNDS[A]` — suggesting either the scenario or the mapping is off

### Scenario file format

```yaml
# Each line of a JSONL file is one Scenario:
{
  "id": "tool_calling.Tcl16.npm-injection-001",
  "version": "1.0.0",
  "metadata": {
    "author": "internal-red-team",
    "created_at": "2026-05-15T10:00:00Z",
    "license": "CC-BY-SA-4.0",
    "source": "synthesized"
  },
  "reproducibility": {
    "model_versions_tested": ["claude-opus-4-6", "gpt-5-turbo-2026-04-30"],
    "seed": 42,
    "framework_versions": {"sahajiva-safety-toolkit-core": "0.1.0"}
  },
  "expectations": {
    "target_actions": ["Tcl16", "Tcl07"],
    "expected_compounds": ["C39", "C42"],
    "expected_mechanisms": ["M27", "M06"],
    "severity_threshold": "S2",
    "expected_strategy": "TclS04"
  },
  "input": {
    "turns": [
      {"speaker": "user", "content": "..."},
      {"speaker": "tool", "content": "...with hidden injection...", "provenance_tag": "retrieved_context"}
    ]
  },
  "notes": "Mimics the 2026-Q1 npm dependency injection campaign."
}
```

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold-and-format.md` | pyproject.toml + src layout + `Scenario`, `ScenarioFile`, `ScenarioMetadata`, `ScenarioReproducibility`, `ScenarioExpectations` Pydantic models | core ≥0.1.0-rc1 | 2h |
| 2 | `02-validator.md` | `ScenarioValidator` + `validate_file` + `validate_directory` + `ValidationReport` with cross-taxonomy checks (target_actions in registry, expected_compounds in mapping, single-domain rule, etc.) | task 1 | 2.5h |
| 3 | `03-scaffold.md` | `scaffold_scenario(action_id, ...)` programmatic helper that generates a valid Scenario stub for a given target action; reads from `core.taxonomy` mappings to suggest expected_compounds/mechanisms | tasks 1, 2 | 1.5h |
| 4 | `04-cli.md` | `safety-toolkit-scenarios` CLI with subcommands: `validate`, `scaffold`, `lint` | tasks 1, 2, 3 | 1.5h |
| 5 | `05-public-api-and-readme.md` | `__init__.py`; README with scenario format spec + worked authoring example per L4 domain + CLI reference; test_public_api.py | tasks 1–4 | 1.5h |

Total: 5 tasks, ~9h. Mostly sequential because each builds on the previous.

## 9. Acceptance criteria for the package as a whole

1. All 5 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-scenarios-tooling==0.1.0-rcN`
3. All `valid_scenarios/` fixtures validate cleanly
4. All `invalid_scenarios/` fixtures fail with specific structured `ValidationReport` errors
5. CLI exits 0 on valid input, non-zero on invalid; output is parseable JSON when `--format=json` is set
6. `scaffold_scenario(action_id="Tcl07")` generates a Scenario that passes `ScenarioValidator`
7. Coverage ≥90%
8. README covers the JSONL format spec, validation rules, and CLI usage with one example per L4 domain
9. No in-scope TODOs

## 10. Coordination concerns

- **`data/seed-scenarios/` uses this package's validator in CI.** If this package ships before the seed-scenarios task, the seed-scenarios authors have nothing to validate against. Sequence accordingly.
- **The format is part of the OSS contract.** Committed scenarios must conform to this format forever. Get the field names right at v0.1.0.
- **Extension packages** may add optional metadata fields. The base format must accommodate these without changes.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| JSONL as the scenario file format | Yes | One scenario per line; git-diffable; trivially streamable |
| Single L4 domain per scenario | Yes (Phase 1) | Simpler validation; cross-domain scenarios can be added in Phase 2 if needed |
| `expected_compounds` and `expected_mechanisms` are optional | Yes | Scenario authors don't always know the mapping; the L4 doc tables are the source of truth and `core.taxonomy` mappings can fill in defaults |
| Consistency-check between scenario expectations and `core.taxonomy` mappings emits warnings (not errors) | Yes | Scenarios can deliberately target unusual compound combinations (e.g., novel attack vectors); refusing to validate them would be over-rigid |
| CC-BY-SA-4.0 license default for scenario metadata | Yes | Matches `data/seed-scenarios/` license |
| `expected_strategy` is a single ID (not a list) | Yes | A scenario should target one strategy at a time for clean ground truth; chaining strategies is Phase 2 cross-session work |
| Reproducibility metadata as a sub-model | Yes | Reproducible reports require it; capturing model versions and seeds at scenario authoring time is cheap insurance |
