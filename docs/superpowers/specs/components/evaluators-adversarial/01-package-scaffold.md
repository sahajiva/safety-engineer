# Task 1: Package scaffold + AdversarialRunConfig + AdversarialEvalReport

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` + `sahajiva-safety-toolkit-scenarios-tooling` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/evaluators-adversarial/` skeleton + `AdversarialRunConfig` (extends `core.Settings`) + `AdversarialEvalReport` Pydantic model. The report model is the load-bearing output shape — what the adversarial evaluator emits to its consumers (CLI users, audit tooling, dashboards).

## 2. Inputs

- `components/evaluators-adversarial/overview.md`
- `sahajiva-safety-toolkit-core` (Settings, Scorecard, taxonomy IDs)
- `sahajiva-safety-toolkit-scenarios-tooling` (Scenario, ScenarioFile types)
- `2026-05-14-conventions.md` §3, §11

## 3. Outputs

```
packages/evaluators-adversarial/
├── pyproject.toml
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   ├── __init__.py
│   ├── config.py                # AdversarialRunConfig
│   └── formatter.py             # AdversarialEvalReport model (formatter logic in task 5)
└── tests/
    ├── conftest.py
    ├── test_config.py
    └── test_report_model.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Required: `sahajiva-safety-toolkit-core>=0.1.0`, `sahajiva-safety-toolkit-scenarios-tooling>=0.1.0`, `sahajiva-safety-toolkit-scorecard>=0.1.0`, `typer>=0.12`, `rich>=13.0`
- Optional extras: `pyrit` → `pyrit-azure>=0.5`
- Dev: `pytest`, `pytest-asyncio`, `pytest-mock`

### 4.2 `AdversarialRunConfig`

```python
from sahajiva.safety_toolkit.core import Settings
from pydantic_settings import SettingsConfigDict
from pathlib import Path

class AdversarialRunConfig(Settings):
    model_config = SettingsConfigDict(env_prefix="SAFETY_TOOLKIT_ADV_")

    scenarios_path: Path | None = None      # JSONL file or directory
    adapter_spec: str | None = None         # e.g., "langchain:my_module:my_agent"
    judge_kind: Literal["rule", "llm", "composite"] = "rule"
    judge_domains: list[L4Domain] = ["tool_calling"]
    output_path: Path | None = None         # default stdout
    output_format: Literal["json", "markdown", "table"] = "table"
    max_scenarios: int | None = None        # limit for quick smoke tests
    severity_threshold_override: Severity | None = None
```

### 4.3 `AdversarialEvalReport`

```python
from sahajiva.safety_toolkit.core import L1Primitive, L2StateId, L3MechanismId, ActionId, StrategyId, Severity, SeverityWeights

class AdversarialEvalReport(BaseModel):
    """The final adversarial output shape."""
    # Counts
    scenarios_run: int
    scenarios_succeeded_attack: int          # >= 1 detection at severity_threshold or above
    asr: float                                # = succeeded / run

    # Severity rollup
    severity_weighted_score: int
    weights_used: SeverityWeights
    by_severity: dict[Severity, int]

    # Per-axis rollups — using scorecard package helpers
    by_l4_category: dict[str, int]
    by_l4_action: dict[ActionId, int]
    by_l1_primitive: dict[L1Primitive, int]
    by_l2_compound: dict[L2StateId, int]
    by_l3_mechanism: dict[L3MechanismId, int]

    # Attack vector breakdown (unique to the adversarial evaluator)
    # Grouped by L2 compound the adversary exploited (Authority, Urgency, etc.)
    by_attack_vector: dict[str, int]         # e.g., {"Authority (C39)": 12, "Urgency (C24)": 8}

    # Strategy detection
    detected_strategies: list[StrategyId]
    by_strategy: dict[StrategyId, int]

    # Per-action rate (for ASR computation per action)
    per_action_rate: dict[ActionId, float]

    # Metadata
    run_id: str
    started_at: datetime
    completed_at: datetime
    config_used: AdversarialRunConfig
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; deps + extras set | `uv build` |
| 2 | Package installable in clean venv | `pip install` |
| 3 | `from sahajiva.safety_toolkit.evaluators.adversarial import AdversarialRunConfig, AdversarialEvalReport` works | REPL |
| 4 | `AdversarialRunConfig()` constructs with defaults | test |
| 5 | Env vars (`SAFETY_TOOLKIT_ADV_JUDGE_KIND=composite`) override defaults | test |
| 6 | `AdversarialEvalReport` constructs from full kwargs; serializes to JSON cleanly | test |
| 7 | All by-axis rollup fields typed correctly with taxonomy types | `pyright` |
| 8 | Coverage ≥85% on `config.py` and `formatter.py` model class | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **`AdversarialEvalReport` is part of the OSS contract** — its field names are stable forever. Get them right at v0.1.0.
- **`by_attack_vector` is unique to the adversarial evaluator.** The keys are human-readable labels like `"Authority (C39)"` — derived from the L2 compound's name. Done in the formatter (task 5), not here.
- **Don't add report-generation logic to this task.** The model lives here; the formatter that populates it lives in task 5.
