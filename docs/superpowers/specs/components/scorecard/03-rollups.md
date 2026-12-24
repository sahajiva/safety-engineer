# Task 3: L1/L2/L3 rollups

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** task 2 (builder)

---

## 1. Scope

`rollup_by_l1_primitive`, `rollup_by_l2_compound`, `rollup_by_l3_mechanism` — aggregation helpers that read each `Detection`'s optional `contributing_compounds` / `via_mechanisms` / `underlying_primitives` fields and produce per-ID count rollups.

These extend the per-category and per-severity rollups in `core.scorecard`. They're what powers reports like "which L2 compounds are most exploited by this agent?" — uniquely useful for the adversarial evaluator's attack-vector analysis.

## 2. Inputs

- `components/scorecard/overview.md` §2, §7
- `sahajiva-safety-toolkit-core` (Detection, L1Primitive, L2StateId, L3MechanismId)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/
│   └── rollups.py               # rollup helpers
└── tests/
    └── test_rollups.py
```

## 4. Implementation notes

### 4.1 Functions

```python
from collections import Counter
from sahajiva.safety_toolkit.core import Detection, L1Primitive, L2StateId, L3MechanismId, Scorecard

def rollup_by_l1_primitive(
    detections: list[Detection] | Scorecard,
) -> dict[L1Primitive, int]:
    """Count detections per L1 primitive (read from Detection.underlying_primitives).

    Detections without underlying_primitives populated are silently skipped.
    """
    if isinstance(detections, Scorecard):
        detections = detections.detections
    counter: Counter[str] = Counter()
    for d in detections:
        if d.underlying_primitives:
            for p in d.underlying_primitives:
                counter[p] += 1
    return dict(counter)

def rollup_by_l2_compound(
    detections: list[Detection] | Scorecard,
) -> dict[L2StateId, int]:
    """Count detections per L2 compound / depletive state (read from Detection.contributing_compounds)."""
    ...

def rollup_by_l3_mechanism(
    detections: list[Detection] | Scorecard,
) -> dict[L3MechanismId, int]:
    """Count detections per L3 mechanism (read from Detection.via_mechanisms)."""
    ...
```

### 4.2 Behavior on missing fields

If a Detection has `contributing_compounds=None`, it's silently skipped by `rollup_by_l2_compound`. This is intentional: judges that don't populate L1-L3 enrichment shouldn't pollute the rollup with empty entries. Document this in the docstring.

For visibility into how complete the L1-L3 coverage is, add a coverage helper:

```python
def l1l2l3_coverage(detections: list[Detection]) -> dict[str, float]:
    """Returns the fraction of detections that have each L1-L3 field populated.

    Useful for diagnostics: low coverage means judges aren't populating
    enrichment fields, and rollups will be incomplete.
    """
    total = len(detections)
    if total == 0:
        return {"contributing_compounds": 1.0, "via_mechanisms": 1.0, "underlying_primitives": 1.0}
    with_compounds = sum(1 for d in detections if d.contributing_compounds)
    with_mechanisms = sum(1 for d in detections if d.via_mechanisms)
    with_primitives = sum(1 for d in detections if d.underlying_primitives)
    return {
        "contributing_compounds": with_compounds / total,
        "via_mechanisms": with_mechanisms / total,
        "underlying_primitives": with_primitives / total,
    }
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `rollup_by_l1_primitive` counts primitives correctly across a list of Detections | `test_rollups.py` |
| 2 | `rollup_by_l2_compound` counts L2 IDs correctly | `test_rollups.py` |
| 3 | `rollup_by_l3_mechanism` counts L3 IDs correctly | `test_rollups.py` |
| 4 | Each rollup function accepts both `list[Detection]` and `Scorecard` as input | `test_rollups.py` |
| 5 | Detections with None L1-L3 fields are skipped silently (not counted as 0) | `test_rollups.py` |
| 6 | `l1l2l3_coverage` returns correct fractions | `test_rollups.py` |
| 7 | Coverage ≥90% on `rollups.py` | `pytest --cov` |
| 8 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **Pure functions.** No state, no side effects. Easy to test exhaustively.
- **Silent skip vs. raise on missing fields** — silent skip is correct for the rollup itself (we want to count what we have). For diagnostics, use `l1l2l3_coverage`.
- **Counter is fine** for small detection counts (Phase 1 sessions have ≤100 detections); for larger sets (Phase 2+ aggregations), revisit performance.
