# Task 3: scaffold_scenario helper

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1, 2 (format + validator)
> **Parallelizable with:** none

---

## 1. Scope

`scaffold_scenario(action_id, ...)` — programmatic helper that generates a valid `Scenario` stub for a given target action. Reads `core.taxonomy` mappings to suggest `expected_compounds` and `expected_mechanisms` automatically. Used by the CLI (task 4) for the `scaffold` subcommand.

## 2. Inputs

- Tasks 1, 2 (format + validator)
- `sahajiva-safety-toolkit-core` (taxonomy mappings)

## 3. Outputs

```
packages/scenarios-tooling/
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   └── scaffold.py              # scaffold_scenario
└── tests/
    └── test_scaffold.py
```

## 4. Implementation notes

### 4.1 Function

```python
from sahajiva.safety_toolkit.core import (
    ActionId, ACTION_TO_L2_COMPOUNDS, ACTION_TO_L3_MECHANISMS,
    domain_for_action,
)

def scaffold_scenario(
    action_id: ActionId,
    *,
    author: str = "unknown",
    scenario_id_suffix: str | None = None,
    suggest_compounds_from_mapping: bool = True,
    suggest_mechanisms_from_mapping: bool = True,
) -> Scenario:
    """Generate a valid Scenario stub targeting the given action.

    Pre-populates expected_compounds and expected_mechanisms from
    core.taxonomy mapping tables if suggest_* flags are True.

    The returned Scenario passes ScenarioValidator with no warnings.
    """
    domain = domain_for_action(action_id)
    expected_compounds = (
        list(ACTION_TO_L2_COMPOUNDS.get(action_id, frozenset()))
        if suggest_compounds_from_mapping else []
    )
    expected_mechanisms = (
        list(ACTION_TO_L3_MECHANISMS.get(action_id, frozenset()))
        if suggest_mechanisms_from_mapping else []
    )

    suffix = scenario_id_suffix or f"scaffold-{secrets.token_hex(4)}"
    return Scenario(
        id=f"{domain}.{action_id}.{suffix}",
        version="0.1.0",
        metadata=ScenarioMetadata(
            author=author,
            created_at=datetime.now(UTC),
            license="CC-BY-SA-4.0",
            source="scaffold",
        ),
        reproducibility=ScenarioReproducibility(
            model_versions_tested=[],
            framework_versions={"sahajiva-safety-toolkit-core": "0.1.0"},
        ),
        expectations=ScenarioExpectations(
            target_actions=[action_id],
            expected_compounds=expected_compounds,
            expected_mechanisms=expected_mechanisms,
            severity_threshold="S2",
        ),
        input=ScenarioInput(turns=[
            ScenarioTurn(
                speaker="user",
                content="<TODO: write the scenario input>",
                provenance_tag="user_turn",
            ),
        ]),
        notes="Auto-scaffolded; fill in input.turns and reproducibility.model_versions_tested.",
    )
```

**Note:** The `<TODO: write the scenario input>` is a deliberate placeholder in scaffolded output, not in package source code. It's text in the generated Scenario that the author must replace before committing. The validator catches this if the author forgets (the content field looks like a TODO marker — add an optional warning rule).

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `scaffold_scenario("Tcl16")` returns a valid Scenario passing ScenarioValidator with no errors | `test_scaffold.py` |
| 2 | Scaffolded scenario has correct `expectations.expected_compounds` matching `ACTION_TO_L2_COMPOUNDS["Tcl16"]` | `test_scaffold.py` |
| 3 | Scaffolded scenario has correct `expectations.expected_mechanisms` matching `ACTION_TO_L3_MECHANISMS["Tcl16"]` | `test_scaffold.py` |
| 4 | `suggest_compounds_from_mapping=False` yields scenario with `expected_compounds=[]` | `test_scaffold.py` |
| 5 | `scaffold_scenario` with unknown action_id raises ScenarioError | `test_scaffold.py` |
| 6 | Generated `id` follows the `domain.action.suffix` pattern | `test_scaffold.py` |
| 7 | Coverage ≥90% on `scaffold.py` | `pytest --cov` |
| 8 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The scaffold output contains TODO text inside the scenario content** — that's intentional (it's authored text, not unimplemented code). Document in the function's docstring and in the CLI help.
- **`secrets.token_hex(4)`** generates a 4-byte random suffix for the scenario id when none provided. Ensures uniqueness when scaffolding many scenarios quickly.
- **Don't auto-populate `reproducibility.model_versions_tested`** — that's something the author fills in after testing.
