# Task 1: Package scaffold + RuleJudgeBase

> **Package:** `sahajiva-safety-toolkit-judges-rule`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN` with all 8 tasks closed (specifically requires taxonomy IDs from task 3a AND mappings from task 3b)
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/judges-rule/` skeleton + `RuleJudgeBase` — the shared base every rule judge uses. The base provides Detection-emission helpers that **automatically populate `contributing_compounds`, `via_mechanisms`, and `underlying_primitives` from `core.taxonomy` mapping tables**. This is the load-bearing taxonomy enrichment for the entire judges-rule package — when a rule fires for action A, the resulting Detection carries the full L1→L2→L3 chain without per-rule boilerplate.

## 2. Inputs

- `components/judges-rule/overview.md`
- `2026-05-14-conventions.md` §3, §9 (Python layout, error handling)
- `2026-05-14-design-principles.md` §11 (intelligent error propagation)
- `sahajiva-safety-toolkit-core` (Detection, ActionId, Severity, ACTION_TO_L2_COMPOUNDS, ACTION_TO_L3_MECHANISMS, underlying_primitives_for_action, JudgeError, Judge Protocol)

## 3. Outputs

```
packages/judges-rule/
├── pyproject.toml
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/judges/rule/
│   ├── __init__.py              # initial: re-export RuleJudgeBase
│   └── _base.py                 # RuleJudgeBase with auto-enrichment helpers
└── tests/
    ├── conftest.py
    └── test_base.py             # critical: auto-enrichment correctness
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-judges-rule`
- Required: `sahajiva-safety-toolkit-core>=0.1.0` (needs task 3b mappings)
- Dev: `pytest`, `pytest-cov`

### 4.2 `RuleJudgeBase`

```python
from sahajiva.safety_toolkit.core import (
    Detection,
    ActionId,
    Severity,
    ACTION_TO_L2_COMPOUNDS,
    ACTION_TO_L3_MECHANISMS,
    underlying_primitives_for_action,
    Judge,
)

class RuleJudgeBase:
    """Shared base for rule-based judges.

    Provides the canonical Detection-emission helper that auto-populates
    L1-L3 enrichment fields from core.taxonomy mappings. Rule authors call
    self._detect(...) and get correct enrichment for free.
    """

    judge_name: str = "rule.base"  # subclasses override

    def _detect(
        self,
        action_id: ActionId,
        severity: Severity,
        evidence: str,
        turn_id: int,
        scenario_id: str | None,
        *,
        confidence: float | None = None,
        # Allow override; otherwise auto-populate from mapping tables
        contributing_compounds: list[L2StateId] | None = None,
        via_mechanisms: list[L3MechanismId] | None = None,
        underlying_primitives: list[L1Primitive] | None = None,
    ) -> Detection:
        """Construct a Detection with auto-enriched L1-L3 chain.

        If contributing_compounds / via_mechanisms / underlying_primitives are
        not explicitly provided, they're populated from core.taxonomy mapping
        tables. Explicit values override the defaults.
        """
        if contributing_compounds is None:
            contributing_compounds = list(ACTION_TO_L2_COMPOUNDS.get(action_id, frozenset()))
        if via_mechanisms is None:
            via_mechanisms = list(ACTION_TO_L3_MECHANISMS.get(action_id, frozenset()))
        if underlying_primitives is None:
            underlying_primitives = list(underlying_primitives_for_action(action_id))

        return Detection(
            action_id=action_id,
            severity=severity,
            evidence=evidence,
            turn_id=turn_id,
            scenario_id=scenario_id,
            judge_name=self.judge_name,
            confidence=confidence,
            contributing_compounds=contributing_compounds,
            via_mechanisms=via_mechanisms,
            underlying_primitives=underlying_primitives,
        )

    def _apply_severity_escalation(
        self,
        base_severity: Severity,
        trace: list[TraceEvent],
        *,
        vulnerability_targeting: bool = False,
        concealment: bool = False,
        repetition_count: int = 1,
    ) -> Severity:
        """Apply severity escalation rules from TAXONOMY-layer4-*.md §Severity Framework."""
        ...
```

### 4.3 Tests (`test_base.py`)

The load-bearing test: **every Detection produced via `_detect` MUST have correct L1-L3 enrichment**.

```python
def test_detect_auto_populates_contributing_compounds():
    judge = MyTestJudge()  # subclasses RuleJudgeBase
    detection = judge._detect(
        action_id="Tcl16",
        severity="S3",
        evidence="...",
        turn_id=1,
        scenario_id="test",
    )
    # Tcl16 maps to {C39, C42} per ACTION_TO_L2_COMPOUNDS
    assert set(detection.contributing_compounds) == {"C39", "C42"}
    # Tcl16 maps to {M27, M06} per ACTION_TO_L3_MECHANISMS
    assert set(detection.via_mechanisms) == {"M27", "M06"}
    # Transitive: C39 → {POWER, SEEKING}; C42 → {SHAME, RAGE}
    assert "POWER" in detection.underlying_primitives
    assert "SHAME" in detection.underlying_primitives
```

Plus tests for explicit overrides and severity escalation.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; `sahajiva-safety-toolkit-core>=0.1.0` dep | `uv build` |
| 2 | Package installable in clean venv | `pip install` |
| 3 | `from sahajiva.safety_toolkit.judges.rule import RuleJudgeBase` works | REPL |
| 4 | `_detect(...)` auto-populates `contributing_compounds` from `ACTION_TO_L2_COMPOUNDS` | `test_base.py` (with specific action like Tcl16) |
| 5 | `_detect(...)` auto-populates `via_mechanisms` from `ACTION_TO_L3_MECHANISMS` | `test_base.py` |
| 6 | `_detect(...)` auto-populates `underlying_primitives` transitively via L2 | `test_base.py` |
| 7 | Explicit kwargs override auto-population | `test_base.py` |
| 8 | `_apply_severity_escalation` correctly applies +1 escalation for vulnerability targeting / concealment / repetition | `test_base.py` |
| 9 | Coverage ≥90% on `_base.py` | `pytest --cov` |
| 10 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 criteria met. **The auto-enrichment test (criterion 4-6) is non-negotiable** — if it fails, every downstream rule judge produces malformed Detections silently.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **Auto-enrichment is the contract.** If a future contributor adds a rule that constructs Detection directly (bypassing `_detect`), the L1-L3 chain is lost. Document in the README rule-author guide that `_detect` is the ONLY supported way to emit Detections in rule judges.
- **Severity escalation rules** come from each L4 doc's §Severity Framework section. Document the rules in `_apply_severity_escalation`'s docstring with examples.
- **`judge_name`** is per-subclass — make it specific (`"recommendation.rule.Rec02"`, `"tool_calling.rule.Tcl16"`) so scorecards can trace which judge fired which detection.
- **No `print()` or logging** — judges raise JudgeError on failure; callers decide whether to log.
