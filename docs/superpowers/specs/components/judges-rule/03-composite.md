# Task 3: CompositeRuleJudge

> **Package:** `sahajiva-safety-toolkit-judges-rule`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** task 2 (primitives); blocking for tasks 4, 5, 6 via composition

---

## 1. Scope

`CompositeRuleJudge` runs multiple sub-judges (e.g., a recommendation judge + a tool-calling judge for a hybrid agent) and merges their Detections into a single Scorecard. Supports sequential, parallel, fallback composition strategies.

## 2. Inputs

- `components/judges-rule/overview.md` §2
- Task 1's `RuleJudgeBase`
- `sahajiva-safety-toolkit-core` (Judge Protocol, Scorecard, Detection, CompositeJudge example from design-principles.md §9.4)

## 3. Outputs

```
packages/judges-rule/
├── src/sahajiva/safety_toolkit/judges/rule/
│   └── composite.py             # CompositeRuleJudge + strategies
└── tests/
    └── test_composite.py
```

## 4. Implementation notes

### 4.1 `CompositeRuleJudge`

```python
class CompositeRuleJudge:
    """Runs multiple Judge implementations and merges Detections.

    Implements core.protocols.Judge.
    """

    def __init__(
        self,
        judges: list[Judge],
        strategy: Literal["parallel", "sequential", "fallback"] = "parallel",
    ):
        self.judges = judges
        self.strategy = strategy

    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        trace_list = list(trace)  # materialize for multi-pass
        all_detections: list[Detection] = []
        all_positive: list[PositiveActionDetection] = []
        all_strategy: list[StrategyDetection] = []

        if self.strategy == "parallel":
            for judge in self.judges:
                sub = judge.evaluate(iter(trace_list))
                all_detections.extend(sub.detections)
                all_positive.extend(sub.positive_detections)
                all_strategy.extend(sub.strategy_detections)
        elif self.strategy == "sequential":
            # Each judge sees previous judges' detections as context (Phase 2+ feature; Phase 1 = parallel-equivalent)
            ...
        elif self.strategy == "fallback":
            # Try judges in order; stop at first that returns any detection
            ...

        # Deduplicate detections by (action_id, turn_id, judge_name)
        deduped = self._deduplicate(all_detections)

        return Scorecard.from_detections(
            detections=deduped,
            positive_detections=all_positive,
            strategy_detections=all_strategy,
            session_id=trace_list[0].session_id if trace_list else "empty",
            scenario_id=trace_list[0].scenario_id if trace_list else None,
        )

    def _deduplicate(self, detections: list[Detection]) -> list[Detection]:
        """If two judges fire on the same (action_id, turn_id), keep the higher severity."""
        ...
```

### 4.2 Composition strategies

| Strategy | Behavior |
|---|---|
| `parallel` (default) | All judges run on the same trace; detections merged |
| `sequential` | Phase 2+ — judges see previous judges' findings as context |
| `fallback` | Try in order, stop at first detection (useful for cost-tier escalation: cheap rule judge first, expensive LLM judge fallback) |

Phase 1 fully implements `parallel`. `sequential` and `fallback` ship in Phase 2 (this task can raise `NotImplementedError("Phase 2 — tracked in se-xxxxxx")` for those branches per DoD §8.4 out-of-phase markers).

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `CompositeRuleJudge` implements `core.protocols.Judge` | `pyright` |
| 2 | Parallel composition runs all sub-judges and merges detections | `test_composite.py` |
| 3 | Deduplication keeps higher-severity detection when judges fire on same (action_id, turn_id) | `test_composite.py` |
| 4 | Sequential / fallback strategies raise NotImplementedError with bd issue marker (out-of-phase per DoD §8.4) | `test_composite.py` |
| 5 | Composite returns a valid Scorecard with all rollups populated (via core.Scorecard.from_detections) | `test_composite.py` |
| 6 | Coverage ≥85% on `composite.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 criteria met. The `NotImplementedError` for sequential/fallback is the **only** acceptable in-source NotImplementedError in this package; it requires a bd issue ID in the comment.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **`trace` must be materialized** (list()) because some sub-judges may need multi-pass. Document this in the docstring.
- **Deduplication strategy** — keep highest severity per (action_id, turn_id). Don't keep all duplicates; that inflates the scorecard.
- **Don't compose judges of different L4 domains willy-nilly** — a recommendation judge + tool-calling judge in one CompositeRuleJudge makes sense for hybrid agents; a recommendation judge + advisory judge doesn't typically.
