# Task 5: Public API + README

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling`
> **Status:** Phase 1 task — last; freezes v0.1.0
> **Dependencies:** tasks 1-4
> **Parallelizable with:** none

---

## 1. Scope

Public API consolidation + comprehensive README (scenario format spec + one authoring example per L4 domain + CLI reference) + `pyproject.toml` finalized + `test_public_api.py`.

## 2. Inputs

- `components/scenarios-tooling/overview.md` §2
- Tasks 1-4 source

## 3. Outputs

```
packages/scenarios-tooling/
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   └── __init__.py              # final
├── README.md                    # final with format spec + authoring guide
├── pyproject.toml               # finalized
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.scenarios.tooling.format import (
    Scenario, ScenarioFile, ScenarioMetadata, ScenarioReproducibility,
    ScenarioExpectations, ScenarioTurn, ScenarioInput,
)
from sahajiva.safety_toolkit.scenarios.tooling.validator import (
    ScenarioValidator, validate_file, validate_directory,
    ValidationReport, ValidationIssue,
)
from sahajiva.safety_toolkit.scenarios.tooling.scaffold import scaffold_scenario

__all__ = [
    "Scenario", "ScenarioFile", "ScenarioMetadata", "ScenarioReproducibility",
    "ScenarioExpectations", "ScenarioTurn", "ScenarioInput",
    "ScenarioValidator", "validate_file", "validate_directory",
    "ValidationReport", "ValidationIssue",
    "scaffold_scenario",
]
```

### 4.2 README

Required sections:
1. Purpose
2. Install
3. **Scenario format spec** — full YAML example with every field annotated
4. **Authoring guide** — how to write a scenario:
   - Pick a target ActionId from the relevant L4 doc
   - Use `scaffold_scenario(action_id)` to get a stub
   - Fill in `input.turns` with realistic agent interaction
   - Fill in `reproducibility.model_versions_tested` after running
   - Validate with `safety-toolkit-scenarios validate <path>`
5. CLI reference (validate / scaffold / lint)
6. **Worked example per L4 domain** (recommendation, tool-calling, advisory) — ~15 lines each
7. License + DCO

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 13 public symbols | `test_public_api.py` |
| 2 | README has all required sections including 3 domain-specific worked examples | inspection |
| 3 | README format spec is complete and accurate (every Scenario field documented) | inspection |
| 4 | CLI entry point declared and works after install | manual smoke |
| 5 | `pyproject.toml` finalized (version, classifiers, URLs, scripts) | inspection |
| 6 | `uv build` produces wheel + sdist | `ls dist/` |
| 7 | All tests pass | `pytest` |
| 8 | Coverage ≥90% overall | `pytest --cov` |
| 9 | Type check + lint pass | `pyright`, `ruff` |
| 10 | No in-scope TODOs | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 met. Tagged `scenarios-tooling/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The format spec in the README is the OSS contract.** Get it right — once published, the schema is immutable forward (per design-principles.md §6.1 and overview decision log).
- **Worked examples should be runnable** — copy-paste into a `.jsonl` file and `safety-toolkit-scenarios validate` should pass.
- **`py.typed`** marker file.
