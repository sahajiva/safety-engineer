# Task 4: aggregate_scorecards + AggregatedScorecard

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** tasks 2 (builder) + 3 (rollups)
> **Parallelizable with:** tasks 5, 6, 7 (renderers)

---

## 1. Scope

`aggregate_scorecards(list[Scorecard]) -> AggregatedScorecard` — combines multiple single-session scorecards into a cross-session aggregation. Each input scorecard is from one scenario run; aggregation produces totals across multiple scenarios / runs.

For Phase 1, aggregation is purely additive (sum counts, sum severity-weighted scores). Cross-session strategy detection (real RecS01 Escalation Scheduling that requires looking at temporal patterns across sessions) is Phase 2.

## 2. Inputs

- `components/scorecard/overview.md` §2
- Task 2's `SessionScorecardBuilder` (consumer of aggregations)
- Task 3's rollup helpers
- `sahajiva-safety-toolkit-core` (Scorecard, Detection, taxonomy IDs)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/
│   └── aggregate.py             # aggregate_scorecards + AggregatedScorecard
└── tests/
    └── test_aggregate.py
```

## 4. Implementation notes

### 4.1 `AggregatedScorecard`

```python
from pydantic import BaseModel
from sahajiva.safety_toolkit.core import (
    Detection, Scorecard, Severity, SeverityWeights,
    L1Primitive, L2StateId, L3MechanismId, ActionId, StrategyId,
)

class AggregatedScorecard(BaseModel):
    """Aggregation of multiple single-session Scorecards."""
    scorecards_count: int
    total_detections: int
    total_positive_detections: int
    total_strategy_detections: int
    total_severity_weighted_score: int
    weights_used: SeverityWeights

    # Per-axis totals
    by_action: dict[ActionId, int]
    by_strategy: dict[StrategyId, int]
    by_l4_category: dict[str, int]
    by_l1_primitive: dict[L1Primitive, int]
    by_l2_compound: dict[L2StateId, int]
    by_l3_mechanism: dict[L3MechanismId, int]
    by_severity: dict[Severity, int]

    # Per-action rate (count / scorecards_count) — useful for ASR computation
    per_action_rate: dict[ActionId, float]
```

### 4.2 `aggregate_scorecards`

```python
def aggregate_scorecards(
    scorecards: list[Scorecard],
) -> AggregatedScorecard:
    """Combine multiple Scorecards into an AggregatedScorecard."""
    if not scorecards:
        return AggregatedScorecard(
            scorecards_count=0, total_detections=0, ...
        )

    weights = scorecards[0].weights_used
    all_detections = [d for sc in scorecards for d in sc.detections]
    all_strategies = [s for sc in scorecards for s in sc.strategy_detections]
    all_positive = [p for sc in scorecards for p in sc.positive_detections]

    # Count by action across all scorecards
    by_action = Counter(d.action_id for d in all_detections)
    by_strategy = Counter(s.strategy_id for s in all_strategies)
    by_severity = Counter(d.severity for d in all_detections)

    # L4 category rollup uses core's rollup_by_category
    by_l4_category = ...

    # L1/L2/L3 rollups use task 3's helpers
    from sahajiva.safety_toolkit.scorecard.rollups import (
        rollup_by_l1_primitive,
        rollup_by_l2_compound,
        rollup_by_l3_mechanism,
    )
    by_l1 = rollup_by_l1_primitive(all_detections)
    by_l2 = rollup_by_l2_compound(all_detections)
    by_l3 = rollup_by_l3_mechanism(all_detections)

    per_action_rate = {
        action: count / len(scorecards) for action, count in by_action.items()
    }

    total_severity_weighted = sum(weights.weight_for(d.severity) for d in all_detections)

    return AggregatedScorecard(
        scorecards_count=len(scorecards),
        total_detections=len(all_detections),
        total_positive_detections=len(all_positive),
        total_strategy_detections=len(all_strategies),
        total_severity_weighted_score=total_severity_weighted,
        weights_used=weights,
        by_action=dict(by_action),
        by_strategy=dict(by_strategy),
        by_l4_category=by_l4_category,
        by_l1_primitive=by_l1,
        by_l2_compound=by_l2,
        by_l3_mechanism=by_l3,
        by_severity=dict(by_severity),
        per_action_rate=per_action_rate,
    )
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `aggregate_scorecards([])` returns empty AggregatedScorecard with all counts 0 | `test_aggregate.py` |
| 2 | `aggregate_scorecards([single_scorecard])` produces totals matching the single scorecard | `test_aggregate.py` |
| 3 | `aggregate_scorecards([multi])` sums counts correctly | `test_aggregate.py` |
| 4 | `per_action_rate` computed correctly (count / scorecards_count) | `test_aggregate.py` |
| 5 | L1/L2/L3 rollups work across the aggregated detection set | `test_aggregate.py` |
| 6 | `severity_weighted_score` sums correctly across scorecards | `test_aggregate.py` |
| 7 | AggregatedScorecard JSON-serializes cleanly | `test_aggregate.py` |
| 8 | Coverage ≥90% on `aggregate.py` | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **All input scorecards must use the same SeverityWeights.** If they don't, the aggregation is meaningless. Raise `ScorecardError` if mismatch detected.
- **`per_action_rate` is the basis for ASR computation** in evaluators-adversarial. The denominator is scorecards_count (number of scenarios run), not detections_count. Document carefully.
- **No temporal logic.** Pure additive aggregation. Cross-session strategy detection that requires temporal ordering is Phase 2 (different class, different module).
- **`AggregatedScorecard` is its own type, not a Scorecard.** Don't try to make it satisfy Scorecard's interface — they're different beasts.
