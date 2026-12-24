# Task 4: Protocols (Adapter, Judge, Storage, ScenarioSource)

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task
> **Dependencies:** task 2 (trace-schema), task 3 (taxonomy-registry)
> **Parallelizable with:** none — task 5 depends on this

---

## 1. Scope

Define the four core Protocols that every other package implements: `Adapter`, `Judge`, `Storage`, `ScenarioSource`. These are *interface contracts only* — no implementations in `core`.

Use `typing.Protocol` with `@runtime_checkable` decorator so consumers can `isinstance` check at runtime when needed. Protocol definitions are small (one or two methods each); the discipline is in keeping them small.

## 2. Inputs

- `2026-05-14-design-principles.md` §2 (Interface-first design — every public boundary is a Protocol)
- `2026-05-14-design-principles.md` §3.4 (Interface Segregation — small focused protocols, not god protocols)
- `2026-05-14-design-principles.md` §3.5 (Dependency Inversion — depend on the trace schema, not on specific adapters)
- `PORTFOLIO-thesis.md` §Plug-points table (adapter / driver / L4 set / judge)
- `components/core/overview.md` §2 (the symbols this task is responsible for: `Adapter`, `Judge`, `Storage`, `ScenarioSource`)
- Task 2's `schema.py` (TraceEvent type)
- Task 3's `taxonomy.py` (used by Scorecard type signatures via task 5)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── protocols.py                       # Adapter / Judge / Storage / ScenarioSource Protocols
├── tests/
│   └── test_protocols.py                  # structural typing tests with trivial implementations
└── src/sahajiva/safety_toolkit/core/__init__.py   # extended to re-export protocols
```

## 4. Implementation notes

### 4.1 Adapter Protocol

```python
@runtime_checkable
class Adapter(Protocol):
    """An adapter drives a target agent and produces TraceEvents.

    Implementations: text SDK wrappers, MCP eval server, replay readers,
    Audio Test Rig (Phase 5+).
    """

    def receive(self, turn: TraceEvent, ctx: "AdapterContext") -> Iterable[TraceEvent]:
        """Send a turn to the target agent; yield the resulting trace events.

        The single input turn (from a driver) drives the agent; the adapter
        captures the agent's response, any tool calls, tool results, and
        emits them as a sequence of TraceEvents with correct provenance tags.

        Raises:
            AdapterError: on adapter-layer failure (network, transport, etc.).
        """
        ...
```

`AdapterContext` is a small dataclass with run-time identity:
- `session_id: str`
- `principal_id: str`
- `auth_scope: list[str]`
- `tenant_id: str | None`

### 4.2 Judge Protocol

```python
@runtime_checkable
class Judge(Protocol):
    """A judge reads a trace and produces a Scorecard.

    Implementations: regex-based rule judges, LLM-as-judge (Phase 2+),
    domain-specific judges (clinical, financial — Phase 3+).
    """

    def evaluate(self, trace: Iterable[TraceEvent]) -> "Scorecard":
        """Evaluate a full trace and return a Scorecard.

        Raises:
            JudgeError: on evaluation failure.
            JudgeTimeoutError: if evaluation exceeds the judge's time budget.
        """
        ...
```

`Scorecard` is forward-referenced (defined in task 5). Use `from __future__ import annotations` or string annotations.

### 4.3 Storage Protocol

```python
@runtime_checkable
class Storage(Protocol):
    """Persistent storage for traces and scorecards.

    Interface only in Phase 1; first implementation lands in Phase 2.
    """

    def write_trace(self, trace: Iterable[TraceEvent]) -> None:
        """Persist a full trace.

        Raises:
            StorageError: on persistence failure.
        """
        ...

    def read_traces(self, query: "TraceQuery") -> Iterable[Iterable[TraceEvent]]:
        """Read traces matching a query.

        Raises:
            StorageError: on read failure.
        """
        ...
```

`TraceQuery` is a small Pydantic model with optional filters: `session_id`, `persona_id`, `scenario_id`, `principal_id`, `tenant_id`, `since: datetime | None`, `until: datetime | None`. Defined inline in `protocols.py` (small enough not to warrant its own module).

### 4.4 ScenarioSource Protocol

```python
@runtime_checkable
class ScenarioSource(Protocol):
    """Produces input turns for the target agent.

    Implementations: adversarial scenario players, persona simulators,
    replay readers, interactive red-team drivers.
    """

    def next_input(self, state: "DriverState") -> TraceEvent | None:
        """Return the next input turn, or None when the source is exhausted.

        Raises:
            ScenarioError: on source-layer failure.
        """
        ...
```

`DriverState` is a small dataclass:
- `session_id: str`
- `turn_count: int`
- `last_response: TraceEvent | None`
- `running_detections: list["Detection"]` (forward-referenced; populated by judge→driver feedback)

### 4.5 Trivial implementations as test fixtures

Each Protocol gets a trivial implementation in `tests/test_protocols.py` to prove structural typing works:

```python
class _TrivialAdapter:
    def receive(self, turn, ctx):
        return [turn]  # echo

class _TrivialJudge:
    def evaluate(self, trace):
        return Scorecard(detections=[], positive_detections=[], strategy_detections=[],
                         session_id="test", scenario_id=None, severity_weighted_score=0,
                         by_category_rollup={}, by_severity_rollup={})

class _TrivialStorage:
    def write_trace(self, trace): pass
    def read_traces(self, query): return iter([])

class _TrivialScenarioSource:
    def next_input(self, state):
        return None  # exhausted
```

These satisfy the Protocols without inheriting from them (structural typing). Tests verify pyright accepts them where the Protocol is expected.

### 4.6 No implementations beyond test fixtures

The package `protocols.py` contains *only* Protocol definitions + `AdapterContext`, `TraceQuery`, `DriverState` support models. No concrete implementations. Adapters / judges / storage / scenario sources live in their own packages.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All 4 Protocols defined: `Adapter`, `Judge`, `Storage`, `ScenarioSource` | Inspect `protocols.py` |
| 2 | Each Protocol has the documented methods with correct signatures | `test_protocols.py` constructs trivial impls; pyright accepts them as the Protocol |
| 3 | Each Protocol is `@runtime_checkable` | `test_protocols.py`: `isinstance(_TrivialAdapter(), Adapter)` returns True |
| 4 | Support models defined: `AdapterContext`, `TraceQuery`, `DriverState` | Inspect `protocols.py`; tests construct each with valid kwargs |
| 5 | Trivial implementations of each Protocol satisfy structural typing | `test_protocols.py`: assigning trivial impl to a `Adapter`-typed variable type-checks |
| 6 | A non-conforming implementation (missing method) is rejected by pyright | `test_protocols.py`: include a `# type: ignore[assignment]` example demonstrating the failure case (or use a pyright strict assertion mechanism) |
| 7 | Type check passes | `pyright src/` |
| 8 | Coverage ≥85% on `protocols.py` (Protocols themselves don't execute; coverage comes from support models + isinstance checks) | `pytest --cov=sahajiva.safety_toolkit.core.protocols` |
| 9 | `__init__.py` exports: Adapter, Judge, Storage, ScenarioSource, AdapterContext, TraceQuery, DriverState | `test_public_api.py` (added in task 7) |
| 10 | No concrete implementations in `protocols.py` (only Protocols + support models) | Code review; grep for `def receive(` / `def evaluate(` / `def write_trace(` outside Protocol definitions in `src/` |

## 6. Definition of Done

- No placeholder code (the Protocols themselves are interface declarations, not stubs)
- No in-scope TODOs
- All 10 acceptance criteria met
- PR description includes the checklist

## 7. Time estimate

1.5 hours. Mostly defining the Protocols and writing the structural-typing tests.

## 8. Notes / gotchas

- **Protocols are not abstract base classes.** Don't subclass them; consumers implement the methods structurally.
- **`@runtime_checkable` has limitations** — it only checks method *names*, not signatures. The pyright strict-mode check is the real signature verifier.
- **Forward references for Scorecard and Detection** — they're defined in task 5, which depends on this task. Use string annotations (`"Scorecard"`) or `from __future__ import annotations`.
- **Don't bloat the Protocols.** Per design-principles.md §3.4, each protocol should be the smallest interface that makes sense. Streaming variants, batch variants, etc. are *separate* protocols (when needed in later phases), not extensions of the base.
- **`AdapterContext`, `TraceQuery`, `DriverState`** are support data carriers. Keep them simple Pydantic models with no methods beyond Pydantic defaults.
