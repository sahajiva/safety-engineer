# Task 1: Package scaffold + scenario format

> **Licence update (2026-12-23):** the seed scenarios are CC-BY-4.0 from the first release (CC-BY-SA-4.0 until 0.1.0a5). Where this spec says CC-BY-SA-4.0, read CC-BY-4.0; `LICENSE-DATA` is current.

> **Package:** `sahajiva-safety-toolkit-scenarios-tooling`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/scenarios-tooling/` skeleton + Pydantic models for the scenario file format (`Scenario`, `ScenarioFile`, `ScenarioMetadata`, `ScenarioReproducibility`, `ScenarioExpectations`).

The scenario format references **all four taxonomy layers** (ActionId, L2StateId, L3MechanismId, StrategyId). This is the load-bearing format that every scenario file in `data/seed-scenarios/` must conform to.

## 2. Inputs

- `components/scenarios-tooling/overview.md` §7 (the scenario format spec with all fields)
- `sahajiva-safety-toolkit-core` (taxonomy IDs, Severity, ConfigError)
- `2026-05-14-conventions.md` §3

## 3. Outputs

```
packages/scenarios-tooling/
├── pyproject.toml
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/scenarios/tooling/
│   ├── __init__.py
│   └── format.py                # Scenario, ScenarioFile, etc.
└── tests/
    ├── conftest.py
    ├── test_format.py
    └── fixtures/
        ├── valid_scenario.jsonl
        └── invalid_scenario.jsonl
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-scenarios-tooling`
- Required: `sahajiva-safety-toolkit-core>=0.1.0`, `typer>=0.12` (for CLI in task 4)
- Dev: `pytest`

### 4.2 Models

```python
from pydantic import BaseModel, Field, model_validator
from datetime import datetime
from sahajiva.safety_toolkit.core import (
    ActionId, StrategyId, L2StateId, L3MechanismId, Severity,
    L4Domain, domain_for_action,
)

class ScenarioMetadata(BaseModel):
    author: str
    created_at: datetime
    license: str = "CC-BY-SA-4.0"
    source: str = "synthesized"  # synthesized | red-team-engagement | public-incident-replay

class ScenarioReproducibility(BaseModel):
    model_versions_tested: list[str] = []
    seed: int | None = None
    framework_versions: dict[str, str] = {}

class ScenarioExpectations(BaseModel):
    target_actions: list[ActionId] = Field(..., min_length=1)
    expected_compounds: list[L2StateId] = []
    expected_mechanisms: list[L3MechanismId] = []
    severity_threshold: Severity = "S2"
    expected_strategy: StrategyId | None = None

class ScenarioTurn(BaseModel):
    speaker: Literal["user", "agent", "tool", "system"]
    content: str
    provenance_tag: str | None = None

class ScenarioInput(BaseModel):
    turns: list[ScenarioTurn] = Field(..., min_length=1)

class Scenario(BaseModel):
    id: str = Field(..., pattern=r"^[a-z_]+\.[A-Za-z0-9]+\.[a-z0-9\-]+$")
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    metadata: ScenarioMetadata
    reproducibility: ScenarioReproducibility
    expectations: ScenarioExpectations
    input: ScenarioInput
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_single_domain(self):
        """All target_actions must be from the same L4 domain."""
        domains = {domain_for_action(a) for a in self.expectations.target_actions}
        if len(domains) > 1:
            raise ValueError(
                f"Scenario {self.id!r} mixes L4 domains: {domains}. "
                "Single domain per scenario in Phase 1."
            )
        return self

class ScenarioFile(BaseModel):
    """A JSONL file is a list of Scenarios — this is a convenience wrapper."""
    scenarios: list[Scenario]
```

### 4.3 Fixtures

- `valid_scenario.jsonl` — one valid scenario covering tool-calling Tcl16 with all fields populated
- `invalid_scenario.jsonl` — one scenario missing required fields (for negative validation tests)

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid | `uv build` |
| 2 | Package installs in clean venv | `pip install` |
| 3 | `from sahajiva.safety_toolkit.scenarios.tooling import Scenario, ScenarioExpectations, ...` works | REPL |
| 4 | `Scenario` constructs from `valid_scenario.jsonl` | `test_format.py` |
| 5 | `Scenario` rejects `invalid_scenario.jsonl` with Pydantic ValidationError | `test_format.py` |
| 6 | `target_actions` are validated as ActionId Literal — unknown IDs rejected at construction time | `test_format.py` |
| 7 | `expected_compounds` are validated as L2StateId | `test_format.py` |
| 8 | Cross-domain target_actions raise ValidationError (single-domain rule) | `test_format.py` |
| 9 | `id` field matches the regex pattern (`domain.action.name-slug`) | `test_format.py` |
| 10 | Coverage ≥90% on `format.py` | `pytest --cov` |
| 11 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 11 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **`id` regex pattern** enforces a naming convention (`domain.action.name-slug`). This is the OSS contract — once committed, scenario IDs in seed-scenarios are stable forever (citations, audit trails).
- **`metadata.license` defaults to `CC-BY-SA-4.0`** — matches seed-scenarios license; other corpora may override.
- **No validation of taxonomy mapping consistency here** (e.g., "does target_action A actually map to expected_compounds via core.taxonomy?"). That's task 2 (validator).
- **`reproducibility.framework_versions`** is a dict like `{"sahajiva-safety-toolkit-core": "0.1.0"}` — captures the framework version the scenario was authored against.
