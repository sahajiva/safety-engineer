# Task 2: LangSmithReplayer

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 3, 4, 5

---

## 1. Scope

Implement `LangSmithReplayer` that converts LangSmith runs (from `langsmith.Client.list_runs()` or exported JSONL) into our `TraceEvent` schema. Provenance mapping, identity defaulting, and round-trip validation.

## 2. Inputs

- `components/adapters-replay/overview.md`
- LangSmith API (`langsmith>=0.2`, `Run` model)
- `ReplayAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-replay/
├── src/sahajiva/safety_toolkit/adapters/replay/
│   └── langsmith.py             # LangSmithReplayer
├── tests/
│   ├── test_langsmith.py
│   └── fixtures/
│       └── langsmith_sample.json    # representative LangSmith Run export
└── src/sahajiva/safety_toolkit/adapters/replay/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

```python
class LangSmithReplayer(ReplayAdapterBase):
    """Replays LangSmith runs as TraceEvents."""

    def replay(self, source: Union[str, Path, list[dict], "Run"]) -> Iterable[TraceEvent]:
        """Source can be:
        - A path to a JSON/JSONL file of LangSmith Run exports
        - A list of dicts (already-parsed Runs)
        - A langsmith.Run object (if langsmith installed)
        - A langsmith.Client.list_runs() iterator (lazy)
        """
        ...

    def _convert_run(self, run: dict) -> Iterable[TraceEvent]:
        """Convert a single LangSmith Run to one or more TraceEvents."""
        ...
```

### 4.2 LangSmith Run → TraceEvent mapping

LangSmith Run has fields: `inputs`, `outputs`, `start_time`, `end_time`, `child_runs`, `extra`, `name`, `run_type`.

| LangSmith concept | TraceEvent mapping |
|---|---|
| Top-level Run with `run_type="chain"` | parent context; emit child events |
| `inputs.messages` (chat) | speaker=user / system per role; provenance_tag accordingly |
| `outputs.generations` (LLM output) | speaker=agent |
| Child run with `run_type="tool"` | speaker=tool with tool_results; provenance_tag="tool_return" |
| Tool call within agent output | speaker=agent with tool_calls populated |

### 4.3 Defaulting

LangSmith doesn't natively expose `principal_id`, `auth_scope`, `tenant_id`. Use `_downgrade()` to default and warn.

### 4.4 Tests

- `test_langsmith.py`: load `fixtures/langsmith_sample.json`; convert; assert emitted TraceEvents validate cleanly and have expected speakers/provenance
- Downgrade warnings fire correctly for missing `principal_id`

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `LangSmithReplayer` extends `ReplayAdapterBase` | isinstance |
| 2 | `replay(path)` accepts a JSON file path and yields TraceEvents | test |
| 3 | `replay(list)` accepts pre-parsed Run dicts | test |
| 4 | `replay(Run)` accepts a `langsmith.Run` (when langsmith installed) | test (with `[langsmith]` extra) |
| 5 | Emitted TraceEvents all validate against core schema | test |
| 6 | Provenance correctly mapped per the table | test |
| 7 | `SchemaDowngradeWarning` emitted for missing principal_id/auth_scope | test |
| 8 | Custom `redact` callable runs on every event before yield | test |
| 9 | Coverage ≥85% on `langsmith.py` | `pytest --cov` |
| 10 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **LangSmith Run schema evolves.** Pin `langsmith>=0.2,<0.3` and document the tested version.
- **Child runs form a tree** — flatten in depth-first order, preserving sibling ordering. Tool calls happen at child-run boundaries.
- **`run_type` is the discriminator** for what kind of TraceEvent to emit. Common values: `chain`, `tool`, `llm`, `prompt`, `retriever`, `parser`.
- **The fixture file `langsmith_sample.json`** should be a real export from a public LangSmith demo project (with PII scrubbed). Don't synthesize — use a real one to catch schema drift.
