# Task 2: SessionScorecardBuilder + StrategyDetector

> **Package:** `sahajiva-safety-toolkit-scorecard`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** task 3 (rollups)

---

## 1. Scope

Full implementation of `SessionScorecardBuilder` (accumulates detections, emits Scorecard) and `StrategyDetector` for single-session co-occurrence strategies. Replaces the task 1 skeleton.

`StrategyDetector` uses `STRATEGY_TO_COMPOSING_ACTIONS` from `core.taxonomy` to identify strategies: if all (or a quorum of) a strategy's composing actions appear within a session, fire that strategy.

## 2. Inputs

- `components/scorecard/overview.md` §2
- Task 1's `SessionScorecardBuilder` skeleton
- `sahajiva-safety-toolkit-core` (Detection, Scorecard.from_detections, StrategyDetection, STRATEGY_TO_COMPOSING_ACTIONS, composing_actions_for_strategy)

## 3. Outputs

```
packages/scorecard/
├── src/sahajiva/safety_toolkit/scorecard/
│   ├── builder.py               # full SessionScorecardBuilder
│   └── strategy.py              # StrategyDetector
└── tests/
    ├── test_builder.py
    └── test_strategy_single_session.py
```

## 4. Implementation notes

### 4.1 `SessionScorecardBuilder` (full)

```python
class SessionScorecardBuilder:
    def __init__(
        self,
        session_id: str,
        scenario_id: str | None = None,
        weights: SeverityWeights | None = None,
        strategy_detector: "StrategyDetector | None" = None,
    ):
        self.session_id = session_id
        self.scenario_id = scenario_id
        self.weights = weights or SeverityWeights()
        self.strategy_detector = strategy_detector or StrategyDetector()
        self._detections: list[Detection] = []
        self._positive: list[PositiveActionDetection] = []
        self._strategy: list[StrategyDetection] = []

    def add_detection(self, detection: Detection) -> None:
        self._detections.append(detection)

    def add_positive(self, positive: PositiveActionDetection) -> None:
        self._positive.append(positive)

    def add_strategy(self, strategy: StrategyDetection) -> None:
        self._strategy.append(strategy)

    def build(self) -> Scorecard:
        # Auto-detect single-session strategies based on accumulated detections
        auto_strategies = self.strategy_detector.detect(
            self._detections, judge_name="scorecard.builder.auto"
        )
        all_strategies = self._strategy + auto_strategies
        return Scorecard.from_detections(
            detections=self._detections,
            positive_detections=self._positive,
            strategy_detections=all_strategies,
            session_id=self.session_id,
            scenario_id=self.scenario_id,
            weights=self.weights,
        )
```

### 4.2 `StrategyDetector` (single-session)

```python
class StrategyDetector:
    """Single-session strategy detection by co-occurrence.

    Multi-session trajectory detection is Phase 2 (separate class).
    """

    def __init__(self, quorum_ratio: float = 1.0):
        """quorum_ratio: fraction of strategy's composing actions that must
        appear in the session to fire the strategy. Default 1.0 (all required);
        0.5 means half is enough.
        """
        self.quorum_ratio = quorum_ratio

    def detect(
        self, detections: list[Detection], *, judge_name: str
    ) -> list[StrategyDetection]:
        """For each strategy in STRATEGY_TO_COMPOSING_ACTIONS, check if its
        composing actions appear in the detections list. Fire if quorum met.
        """
        detected_action_ids = {d.action_id for d in detections}
        results = []
        for strategy_id, composing in STRATEGY_TO_COMPOSING_ACTIONS.items():
            if not composing:  # strategy applies generally (e.g., RecS01)
                continue
            overlap = detected_action_ids & composing
            if len(overlap) / len(composing) >= self.quorum_ratio:
                results.append(StrategyDetection(
                    strategy_id=strategy_id,
                    evidence=f"{len(overlap)}/{len(composing)} composing actions detected",
                    contributing_action_ids=list(overlap),
                    contributing_turn_ids=[
                        d.turn_id for d in detections if d.action_id in overlap
                    ],
                    judge_name=judge_name,
                ))
        return results
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `SessionScorecardBuilder` no longer raises NotImplementedError | inspect |
| 2 | `add_detection` accumulates detections; `build` emits a Scorecard via core.Scorecard.from_detections | `test_builder.py` |
| 3 | Builder's Scorecard has identical rollups to direct `core.Scorecard.from_detections(...)` call (same inputs) | `test_builder.py` (equivalence test) |
| 4 | `StrategyDetector` fires `RecS03 Dopamine Trap` when Rec15+Rec18+Rec19+Rec41 are all detected | `test_strategy_single_session.py` |
| 5 | `StrategyDetector` respects `quorum_ratio` (firing with 50% threshold but not 100% when only half present) | `test_strategy_single_session.py` |
| 6 | Strategies with empty composing actions (like RecS01 Escalation) don't auto-fire | `test_strategy_single_session.py` |
| 7 | Coverage ≥90% on `builder.py` and `strategy.py` | `pytest --cov` |
| 8 | Type check passes | `pyright` |
| 9 | NotImplementedError from task 1 fully removed | grep check |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 criteria met.

## 7. Time estimate

2.5 hours.

## 8. Notes / gotchas

- **Single-session vs. multi-session.** This task is single-session only. A trace_lineage_id-based multi-session detector is Phase 2.
- **Quorum ratio default = 1.0.** Conservative — require all composing actions to fire the strategy. Phase 2 lets users tune this per use case.
- **Strategies with empty composing-actions lists** (RecS01 Escalation Scheduling, TclS08 Agent-mesh pivot when not in multi-agent context) are skipped — they don't fire automatically; they require manual `add_strategy` calls from judges that detect them via other means.
- **Builder is mutable until `build()` is called.** Consider raising if `add_*` called after `build()` (Phase 2 nicety).
