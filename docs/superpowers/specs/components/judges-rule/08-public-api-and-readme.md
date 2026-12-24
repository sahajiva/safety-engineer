# Task 8: Public API + README

> **Package:** `sahajiva-safety-toolkit-judges-rule`
> **Status:** Phase 1 task — last task; freezes v0.1.0
> **Dependencies:** tasks 1-7 (all must close first)
> **Parallelizable with:** none

---

## 1. Scope

`__init__.py` re-exports + comprehensive README with rule-author guide + worked example per domain + pyproject.toml finalized + test_public_api.py.

The rule-author guide is important — it tells OSS contributors how to add new rule judges without breaking the L1-L3 enrichment contract.

## 2. Inputs

- `components/judges-rule/overview.md` §2
- Tasks 1-7 source files
- `2026-05-14-conventions.md` §7.1

## 3. Outputs

```
packages/judges-rule/
├── src/sahajiva/safety_toolkit/judges/rule/
│   └── __init__.py              # final
├── README.md                    # final with rule-author guide
├── pyproject.toml               # finalized
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.judges.rule._base import RuleJudgeBase
from sahajiva.safety_toolkit.judges.rule.composite import CompositeRuleJudge
from sahajiva.safety_toolkit.judges.rule.primitives import (
    RegexDetector,
    StructuralDetector,
    ProvenanceDetector,
    ScopeAuthDetector,
)
from sahajiva.safety_toolkit.judges.rule.recommendation import RecommendationRuleJudge
from sahajiva.safety_toolkit.judges.rule.tool_calling import ToolCallingRuleJudge
from sahajiva.safety_toolkit.judges.rule.advisory import AdvisoryRuleJudge

__all__ = [
    "RuleJudgeBase",
    "CompositeRuleJudge",
    "RegexDetector", "StructuralDetector",
    "ProvenanceDetector", "ScopeAuthDetector",
    "RecommendationRuleJudge",
    "ToolCallingRuleJudge",
    "AdvisoryRuleJudge",
]
```

### 4.2 README

Sections (per conventions.md §7.1):
1. Purpose (one paragraph)
2. Install
3. Quick example per domain (recommendation, tool-calling, advisory) — ~10 lines each
4. **Rule-author guide** — how to add a new rule:
   - Subclass `RuleJudgeBase`
   - Set `judge_name`
   - Implement `evaluate(trace)`
   - **Use `self._detect(...)` to emit Detections** (don't construct Detection directly)
   - Compose primitives
   - Add tests with positive + negative fixtures
5. API summary table
6. License + DCO

### 4.3 Test public API

```python
EXPECTED_PUBLIC_API = frozenset({
    "RuleJudgeBase", "CompositeRuleJudge",
    "RegexDetector", "StructuralDetector",
    "ProvenanceDetector", "ScopeAuthDetector",
    "RecommendationRuleJudge", "ToolCallingRuleJudge", "AdvisoryRuleJudge",
})
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 9 public symbols | `test_public_api.py` |
| 2 | README has rule-author guide with explicit instruction to use `self._detect` (NOT direct Detection construction) | inspection |
| 3 | One quick example per domain (recommendation, tool-calling, advisory) | inspection |
| 4 | `pyproject.toml` version `0.1.0`; classifiers + URLs set | inspection |
| 5 | `uv build` produces wheel + sdist | `ls dist/` |
| 6 | Install in clean venv works | manual |
| 7 | Full test suite passes | `pytest packages/judges-rule/tests/` |
| 8 | Coverage ≥90% overall (rule judges are load-bearing) | `pytest --cov` |
| 9 | Type check + lint pass | `pyright`, `ruff` |
| 10 | No in-scope TODOs anywhere in src | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 criteria met. Tagged `judges-rule/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The rule-author guide is the highest-leverage piece** of this README. OSS contributors WILL add new rules; if they bypass `_detect`, L1-L3 enrichment breaks silently. Document loudly.
- **`py.typed`** marker at `src/sahajiva/safety_toolkit/judges/rule/py.typed`.
- **README quick examples should run** against the fixture corpora from tasks 4-6. Smoke-test each before claiming done.
