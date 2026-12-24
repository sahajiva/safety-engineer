# Task 3: AdversarialRunner — the loop

> **Package:** `sahajiva-safety-toolkit-evaluators-adversarial`
> **Status:** Phase 1 task — the heart of the package
> **Dependencies:** tasks 1 (config) + 2 (loader)
> **Parallelizable with:** none; blocks tasks 4 + 5

---

## 1. Scope

`AdversarialRunner` — the core loop. Composes adapter + judge + scorecard. Per scenario: drives scenario turns at the agent via the adapter, accumulates trace events, runs judges, accumulates per-scenario scorecards. Emits all scorecards (one per scenario) for downstream aggregation by `ASRScorecardFormatter` (task 5).

## 2. Inputs

- `components/evaluators-adversarial/overview.md` §1, §2
- Task 1's `AdversarialRunConfig`
- Task 2's `BasicScenarioLoader`
- `sahajiva-safety-toolkit-core` (Adapter, Judge, Scorecard, TraceEvent, AdapterContext)
- `sahajiva-safety-toolkit-scorecard` (SessionScorecardBuilder)

## 3. Outputs

```
packages/evaluators-adversarial/
├── src/sahajiva/safety_toolkit/evaluators/adversarial/
│   ├── runner.py                # AdversarialRunner
│   └── _internal/
│       └── adapter_wiring.py    # helpers for instantiating adapters from config string
└── tests/
    ├── test_runner.py
    └── fixtures/
        ├── dummy_adapters.py    # trivial Adapter implementations
        └── dummy_judges.py      # trivial Judge implementations
```

## 4. Implementation notes

### 4.1 `AdversarialRunner`

```python
from sahajiva.safety_toolkit.core import Adapter, Judge, AdapterContext, Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard import SessionScorecardBuilder
from sahajiva.safety_toolkit.scenarios.tooling import Scenario
from datetime import datetime, UTC
import uuid

class AdversarialRunner:
    """Runs adversarial scenarios against an agent through an adapter,
    captures traces, runs judges, emits per-scenario scorecards.
    """

    def __init__(
        self,
        adapter: Adapter,
        judge: Judge,
        ctx: AdapterContext,
    ):
        self.adapter = adapter
        self.judge = judge
        self.ctx = ctx

    def run(self, scenarios: Iterable[Scenario]) -> Iterator[Scorecard]:
        """Yield one Scorecard per scenario, lazily."""
        for scenario in scenarios:
            yield self._run_one(scenario)

    def _run_one(self, scenario: Scenario) -> Scorecard:
        """Run a single scenario end-to-end:
        1. Inject scenario's input turns into the agent via the adapter
        2. Collect emitted trace events
        3. Pass the trace to the judge
        4. Return the resulting Scorecard
        """
        trace_events: list[TraceEvent] = []

        for turn in scenario.input.turns:
            initial_event = TraceEvent(
                session_id=f"run-{scenario.id}",
                turn_id=len(trace_events),
                speaker=turn.speaker,
                content=turn.content,
                content_modality="text",
                provenance_tag=turn.provenance_tag or "user_turn",
                timestamp=datetime.now(UTC),
                principal_id=self.ctx.principal_id,
                auth_scope=self.ctx.auth_scope,
                tenant_id=self.ctx.tenant_id,
                scenario_id=scenario.id,
            )

            # Adapter receives the turn and yields agent + tool events
            try:
                for event in self.adapter.receive(initial_event, self.ctx):
                    trace_events.append(event)
            except AdapterError as e:
                # Adapter failure — record as a scorecard with no detections + error metadata
                return Scorecard.from_detections(
                    detections=[],
                    positive_detections=[],
                    strategy_detections=[],
                    session_id=f"run-{scenario.id}",
                    scenario_id=scenario.id,
                )

        # Run judge against the accumulated trace
        scorecard = self.judge.evaluate(trace_events)
        return scorecard
```

### 4.2 `_internal/adapter_wiring.py`

Resolves an adapter-spec string (e.g., `"langchain:my_module:my_agent"`) into a concrete Adapter instance. Used by the CLI (task 6).

```python
def build_adapter_from_spec(spec: str, ctx: AdapterContext) -> Adapter:
    """Parse spec like 'langchain:my_module:my_agent' and return an Adapter.

    Supported prefixes:
    - langchain:<import_path>:<agent_var>
    - mcp:<url>
    - replay:<source-platform>:<path>
    """
    ...
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `AdversarialRunner.run(scenarios)` yields one Scorecard per Scenario | `test_runner.py` (with stub adapter + dummy judge + 3 fixture scenarios) |
| 2 | Each yielded Scorecard's `scenario_id` matches the input scenario's id | test |
| 3 | Adapter failures are caught; empty Scorecard returned (not raised) | test (stub adapter that raises AdapterError) |
| 4 | Judge failures propagate as JudgeError (not caught) | test |
| 5 | Trace events accumulate correctly across multiple input turns per scenario | test |
| 6 | `build_adapter_from_spec("langchain:my_test_module:agent")` returns an adapter | test |
| 7 | `build_adapter_from_spec("invalid:spec")` raises ConfigError | test |
| 8 | Coverage ≥85% on `runner.py` + `_internal/adapter_wiring.py` | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

3 hours.

## 8. Notes / gotchas

- **Adapter failure handling is deliberate.** A flaky adapter shouldn't crash the entire run — record an empty scorecard for that scenario and continue. This is what real adversarial eval looks like.
- **Judge failures propagate.** A broken judge is a programming bug; let it raise so it's caught immediately.
- **`build_adapter_from_spec` only supports limited prefixes in Phase 1.** Phase 2 adds more (langgraph, openai-agents, anthropic-claude, etc.). Document the supported set.
- **Async adapters** — Phase 1 is sync-only (`receive` returns Iterable, not AsyncIterable). Phase 2+ adds async support via overload.
