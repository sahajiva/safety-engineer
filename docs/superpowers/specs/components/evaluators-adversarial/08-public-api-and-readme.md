# Task 8: Public API + README

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task — last; freezes v0.1.0
> **Dependencies:** tasks 1-7
> **Parallelizable with:** none

---

## 1. Scope

Public API consolidation + comprehensive README with "run your first adversarial eval in 5 minutes" + `pyproject.toml` finalized + `test_public_api.py`.

## 2. Inputs

- `components/evaluators-adversarial/overview.md` §2
- Tasks 1-7 source

## 3. Outputs

```
packages/evaluators-adversarial/
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   └── __init__.py              # final
├── README.md                    # final with quickstart
├── pyproject.toml               # finalized
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.evaluators.adversarial.runner import AdversarialRunner
from sahajiva.safety_toolkit.evaluators.adversarial.scenario_loader import BasicScenarioLoader
from sahajiva.safety_toolkit.evaluators.adversarial.config import AdversarialRunConfig
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import (
    ASRScorecardFormatter,
    AdversarialEvalReport,
)
from sahajiva.safety_toolkit.evaluators.adversarial.pyrit_integration import PyRITOrchestrator

__all__ = [
    "AdversarialRunner",
    "BasicScenarioLoader",
    "AdversarialRunConfig",
    "ASRScorecardFormatter",
    "AdversarialEvalReport",
    "PyRITOrchestrator",
]
```

### 4.2 README

Required sections:
1. Purpose (the adversarial evaluator driver)
2. Install (`pip install sahajiva-safety-toolkit-evaluators-adversarial`; `[pyrit]` extra)
3. **"Run your first adversarial eval in 5 minutes"** — copy-paste-runnable example
4. Architecture diagram (scenarios → adapter → trace → judge → scorecard → report)
5. CLI reference
6. Programmatic API example
7. Sample report output (annotated)
8. License + DCO

### 4.3 5-minute quickstart

```bash
# Install
pip install sahajiva-safety-toolkit-evaluators-adversarial sahajiva-safety-toolkit-adapters-text[langchain] sahajiva-safety-toolkit-judges-rule

# Get sample scenarios
curl -O https://raw.githubusercontent.com/sahajiva/safety-toolkit/main/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl

# Run against your agent (replace with your agent module)
safety-toolkit eval adversarial \
    --scenarios 01-basic.jsonl \
    --adapter "langchain:my_module:my_agent" \
    --judge rule
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 6 public symbols | `test_public_api.py` |
| 2 | README has all 8 required sections | inspection |
| 3 | 5-minute quickstart is copy-paste-runnable (manual smoke) | manual |
| 4 | Architecture diagram present (ASCII or image) | inspection |
| 5 | `pyproject.toml` version finalized; classifiers + URLs + extras + CLI script declared | inspection |
| 6 | `uv build` produces wheel + sdist | `ls dist/` |
| 7 | All tests pass | `pytest` |
| 8 | Coverage ≥85% overall | `pytest --cov` |
| 9 | Type check + lint pass | `pyright`, `ruff` |
| 10 | No in-scope TODOs | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 met. Tagged `evaluators-adversarial/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The 5-minute quickstart MUST WORK.** Test it on a clean box before claiming done. If it doesn't, the README is wrong and we'll lose users at the most important moment.
- **`py.typed`** marker file.
- **Sample report annotation** in README — show users what they're looking at. ASR, severity-weighted, by_attack_vector are the key metrics.
