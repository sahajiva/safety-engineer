# Task 2: ScenarioValidator + validate_file/validate_directory

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (format)
> **Parallelizable with:** task 3 (scaffold helper) after task 1

---

## 1. Scope

`ScenarioValidator` + `validate_file` + `validate_directory` + `ValidationReport`. The validator does:
1. Pydantic-level format validation (handled by task 1's models)
2. Cross-taxonomy consistency checks (target_actions in registry, expected_compounds in mapping)
3. Single-domain rule enforcement
4. Optional mapping-consistency warnings (target_action A but expected_compounds list a compound not in ACTION_TO_L2_COMPOUNDS[A] — surface as a warning, not error)

## 2. Inputs

- `components/scenarios-tooling/overview.md` §2, §4
- Task 1's `Scenario` model
- `sahajiva-safety-toolkit-core` (taxonomy IDs + mappings + ScenarioError)

## 3. Outputs

```
packages/scenarios-tooling/
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   ├── validator.py             # ScenarioValidator + validate_file/validate_directory
│   └── _internal/
│       └── taxonomy_lookups.py  # cross-reference helpers
└── tests/
    ├── test_validator.py
    └── fixtures/
        ├── valid_scenarios/
        │   ├── recommendation_sample.jsonl
        │   ├── tool_calling_sample.jsonl
        │   └── advisory_sample.jsonl
        └── invalid_scenarios/
            ├── missing_target_action.jsonl
            ├── unknown_action_id.jsonl
            ├── compound_not_in_taxonomy.jsonl
            ├── inconsistent_severity.jsonl
            └── cross_domain_targets.jsonl
```

## 4. Implementation notes

### 4.1 `ValidationReport`

```python
class ValidationIssue(BaseModel):
    severity: Literal["error", "warning"]
    scenario_id: str | None
    field: str | None
    message: str

class ValidationReport(BaseModel):
    file_path: Path | None
    total_scenarios: int
    errors: list[ValidationIssue]
    warnings: list[ValidationIssue]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0
```

### 4.2 `ScenarioValidator`

```python
class ScenarioValidator:
    def validate(self, scenario: Scenario) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        # Format validation already happened in Pydantic; check cross-taxonomy:
        for action in scenario.expectations.target_actions:
            if action not in ALL_ACTION_IDS:
                issues.append(ValidationIssue(
                    severity="error", scenario_id=scenario.id,
                    field="target_actions", message=f"Unknown action ID: {action}"
                ))

        for compound in scenario.expectations.expected_compounds:
            if compound not in ALL_L2_STATE_IDS:
                issues.append(ValidationIssue(
                    severity="error", ...
                ))

        for mechanism in scenario.expectations.expected_mechanisms:
            if mechanism not in ALL_L3_MECHANISM_IDS:
                issues.append(ValidationIssue(severity="error", ...))

        # Warning: expected_compounds not in ACTION_TO_L2_COMPOUNDS mapping
        for action in scenario.expectations.target_actions:
            expected_per_mapping = ACTION_TO_L2_COMPOUNDS.get(action, frozenset())
            for compound in scenario.expectations.expected_compounds:
                if compound not in expected_per_mapping:
                    issues.append(ValidationIssue(
                        severity="warning",
                        scenario_id=scenario.id,
                        field="expected_compounds",
                        message=(
                            f"Scenario targets {action} but lists expected compound {compound} "
                            f"which is not in core.taxonomy's ACTION_TO_L2_COMPOUNDS[{action}] = "
                            f"{sorted(expected_per_mapping)}. Either the scenario is targeting "
                            f"an unusual compound (deliberate) or the mapping needs updating."
                        ),
                    ))

        # Warning: expected_strategy's composing actions don't include the target_actions
        if scenario.expectations.expected_strategy:
            composing = STRATEGY_TO_COMPOSING_ACTIONS.get(scenario.expectations.expected_strategy, frozenset())
            if composing and not set(scenario.expectations.target_actions) & composing:
                issues.append(ValidationIssue(
                    severity="warning", ...
                ))

        return issues

def validate_file(path: Path | str) -> ValidationReport: ...
def validate_directory(path: Path | str, recursive: bool = True) -> ValidationReport: ...
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All `valid_scenarios/` fixtures pass validation cleanly (no errors, warnings OK) | `test_validator.py` |
| 2 | `invalid_scenarios/missing_target_action.jsonl` fails with specific error | test |
| 3 | `invalid_scenarios/unknown_action_id.jsonl` fails with specific error | test |
| 4 | `invalid_scenarios/compound_not_in_taxonomy.jsonl` fails with specific error | test |
| 5 | `invalid_scenarios/cross_domain_targets.jsonl` fails with specific error | test |
| 6 | Compound not in mapping → warning (not error) | test |
| 7 | `validate_file` returns ValidationReport with errors + warnings | test |
| 8 | `validate_directory` recursively validates and aggregates | test |
| 9 | `ValidationReport.is_valid` correctly reflects error count | test |
| 10 | Coverage ≥90% on validator.py + _internal/ | `pytest --cov` |
| 11 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 11 met.

## 7. Time estimate

2.5 hours.

## 8. Notes / gotchas

- **Warnings vs. errors:** unknown IDs are errors (scenario is malformed). Mapping mismatches are warnings (scenario might be deliberately targeting an unusual combination).
- **`ValidationReport` is the structured output.** CLI (task 4) serializes it to JSON for `--format=json` output. Don't return strings.
- **`validate_directory` should NOT fail-fast.** Aggregate all errors across all files; return one comprehensive report.
- **Performance:** for large corpora (larger corpora have 1000s of scenarios), validation should be parallelizable. Phase 1 ships single-threaded; mark as Phase 2 optimization.
