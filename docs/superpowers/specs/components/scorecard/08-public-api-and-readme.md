# Task 8: Public API + README

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task — last; freezes v0.1.0
> **Dependencies:** tasks 1-7 (all)
> **Parallelizable with:** none

---

## 1. Scope

Consolidate public API + README + finalize pyproject.toml + test_public_api.py.

## 2. Inputs

- `components/scorecard/overview.md` §2
- Tasks 1-7 source

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/
│   └── __init__.py              # final
├── README.md
├── pyproject.toml               # version finalized
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.scorecard.builder import SessionScorecardBuilder
from sahajiva.safety_toolkit.scorecard.strategy import StrategyDetector
from sahajiva.safety_toolkit.scorecard.aggregate import aggregate_scorecards, AggregatedScorecard
from sahajiva.safety_toolkit.scorecard.rollups import (
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
    l1l2l3_coverage,
)
from sahajiva.safety_toolkit.scorecard.render.json import render_json
from sahajiva.safety_toolkit.scorecard.render.markdown import render_markdown
from sahajiva.safety_toolkit.scorecard.render.table import render_table, render_table_to_console

__all__ = [
    "SessionScorecardBuilder",
    "StrategyDetector",
    "aggregate_scorecards", "AggregatedScorecard",
    "rollup_by_l1_primitive", "rollup_by_l2_compound", "rollup_by_l3_mechanism",
    "l1l2l3_coverage",
    "render_json", "render_markdown", "render_table", "render_table_to_console",
]
```

### 4.2 README

- Purpose
- Install
- "Building a scorecard from detections" example
- "Aggregating across scenarios" example
- "Rendering" examples (JSON, markdown, table)
- API summary table

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 12 public symbols | `test_public_api.py` |
| 2 | README has all required sections + worked examples | inspection |
| 3 | pyproject.toml finalized | inspection |
| 4 | `uv build` produces wheel + sdist | `ls dist/` |
| 5 | All tests pass | `pytest` |
| 6 | Coverage ≥90% overall | `pytest --cov` |
| 7 | Type check + lint pass | `pyright`, `ruff` |
| 8 | No in-scope TODOs (the `_internal/trajectory_skeleton.py` Phase 2 marker is the only acceptable one) | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met. Tagged `scorecard/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **`py.typed`** marker file.
- **Document the `_internal/trajectory_skeleton.py` Phase 2 marker** in the README so users know that multi-session strategy detection is coming.
