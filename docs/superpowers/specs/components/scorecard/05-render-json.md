# Task 5: JSON renderer

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (builder)
> **Parallelizable with:** tasks 3, 4, 6, 7

---

## 1. Scope

`render_json(scorecard) -> str` — produces a stable JSON representation of a Scorecard or AggregatedScorecard. Round-trips through `core.Scorecard.model_validate_json`.

## 2. Inputs

- `components/scorecard/overview.md` §2
- `sahajiva-safety-toolkit-core` (Scorecard model)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/render/
│   ├── __init__.py
│   └── json.py                  # render_json
└── tests/
    └── test_render_json.py
```

## 4. Implementation notes

### 4.1 Function

```python
from sahajiva.safety_toolkit.core import Scorecard

def render_json(
    scorecard: Scorecard | AggregatedScorecard,
    *,
    indent: int | None = 2,
) -> str:
    """Render a Scorecard or AggregatedScorecard to JSON.

    For Scorecard, produces output that round-trips through
    `Scorecard.model_validate_json(...)` cleanly.
    """
    return scorecard.model_dump_json(indent=indent)
```

Trivial wrapper around Pydantic's serialization, but exposed under our render namespace for consistency with other renderers.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `render_json(scorecard)` produces valid JSON | json.loads succeeds |
| 2 | Round-trip: `Scorecard.model_validate_json(render_json(sc))` produces an equivalent Scorecard | `test_render_json.py` |
| 3 | `indent=None` produces compact output | test |
| 4 | `indent=2` produces pretty-printed output | test |
| 5 | Works for AggregatedScorecard too | test |
| 6 | Coverage ≥90% | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8.

## 7. Time estimate

1 hour.

## 8. Notes / gotchas

- **This is a thin wrapper.** Don't add custom serialization logic — Pydantic's `model_dump_json` does the right thing. The wrapper exists for API consistency with markdown / table renderers.
