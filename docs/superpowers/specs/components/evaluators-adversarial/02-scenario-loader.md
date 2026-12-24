# Task 2: BasicScenarioLoader

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** none directly; blocks task 3

---

## 1. Scope

`BasicScenarioLoader` — reads scenario JSONL files via `sahajiva-safety-toolkit-scenarios-tooling`, validates them, yields `Scenario` objects one at a time. Implements `core.protocols.ScenarioSource`.

## 2. Inputs

- `components/evaluators-adversarial/overview.md` §2
- `sahajiva-safety-toolkit-scenarios-tooling` (Scenario, ScenarioValidator, validate_file)
- `sahajiva-safety-toolkit-core` (ScenarioSource Protocol, ScenarioError)

## 3. Outputs

```
packages/evaluators-adversarial/
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   └── scenario_loader.py       # BasicScenarioLoader
└── tests/
    ├── test_scenario_loader.py
    └── fixtures/
        ├── sample_scenarios.jsonl   # 3-5 valid scenarios
        └── invalid_scenarios.jsonl  # for error handling tests
```

## 4. Implementation notes

### 4.1 Class shape

```python
from pathlib import Path
from typing import Iterator
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, validate_file
from sahajiva.safety_toolkit.core import ScenarioError

class BasicScenarioLoader:
    """Loads scenarios from JSONL file(s), validates each, yields Scenarios.

    Implements core.protocols.ScenarioSource-shaped iteration.
    """

    def __init__(
        self,
        source: Path | str,
        *,
        validate: bool = True,
        max_scenarios: int | None = None,
    ):
        self.source = Path(source)
        self.validate = validate
        self.max_scenarios = max_scenarios

    def __iter__(self) -> Iterator[Scenario]:
        if self.validate:
            report = validate_file(self.source)
            if not report.is_valid:
                raise ScenarioError(
                    f"Scenario file {self.source} has {len(report.errors)} validation errors",
                    file_path=str(self.source),
                    errors=[e.model_dump() for e in report.errors],
                )

        count = 0
        for line in self.source.open():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            scenario = Scenario.model_validate_json(line)
            yield scenario
            count += 1
            if self.max_scenarios and count >= self.max_scenarios:
                break

    def __len__(self) -> int:
        """Count without loading all into memory."""
        with self.source.open() as f:
            return sum(1 for line in f if line.strip() and not line.startswith("#"))
```

### 4.2 Directory support

If `source` is a directory, recursively find all `*.jsonl` files and yield scenarios from each in lexicographic order.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `BasicScenarioLoader(path)` constructs without I/O | test |
| 2 | Iterating yields valid Scenario objects | `test_scenario_loader.py` |
| 3 | Validates with scenarios-tooling validator by default | test (with `invalid_scenarios.jsonl`) |
| 4 | `validate=False` skips validation; still parses JSONL | test |
| 5 | `max_scenarios=N` stops after N | test |
| 6 | Directory source recursively loads all `*.jsonl` files in lex order | test (with a tmp directory containing 2 jsonl files) |
| 7 | `len(loader)` returns count without loading all scenarios | test (verifies no full enumeration) |
| 8 | Coverage ≥90% on `scenario_loader.py` | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **JSONL with `#` comment lines** is a convenience we ship — useful for marking scenarios as deprecated or annotating files. Some tools don't allow this; we do.
- **`__len__` requires reading the file** but doesn't parse Scenarios. Tradeoff: O(N) but cheap. Good enough for Phase 1.
- **Don't pre-load all scenarios into memory** — large libraries will have 1000s of scenarios. Iterator pattern is the contract.
