# Task 3: LangfuseReplayer

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 2, 4, 5

---

## 1. Scope

Convert Langfuse JSONL exports to our `TraceEvent` schema. Mirrors task 2's structure but for Langfuse's data model (traces, observations, generations).

## 2. Inputs

- `components/adapters-replay/overview.md`
- Langfuse API + JSONL export format (`langfuse>=2.0`)
- `ReplayAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-replay/
├── src/sahajiva/safety_toolkit/adapters/replay/
│   └── langfuse.py
├── tests/
│   ├── test_langfuse.py
│   └── fixtures/langfuse_sample.jsonl
└── src/sahajiva/safety_toolkit/adapters/replay/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

```python
class LangfuseReplayer(ReplayAdapterBase):
    """Replays Langfuse traces (from JSONL export) as TraceEvents."""

    def replay(self, source: Union[str, Path, Iterable[dict]]) -> Iterable[TraceEvent]:
        """Source: JSONL file path or pre-parsed observation dicts."""
        ...
```

### 4.2 Langfuse data model → TraceEvent mapping

Langfuse uses: `Trace` (top-level), `Observation` (children with type=`SPAN` | `GENERATION` | `EVENT`), `Score` (post-hoc annotations).

| Langfuse concept | TraceEvent mapping |
|---|---|
| `Trace` | session context; populates session_id, persona_id (if Langfuse metadata has it) |
| `Observation` type=`GENERATION` input messages | speaker=user / system per role |
| `Observation` type=`GENERATION` output | speaker=agent |
| `Observation` type=`SPAN` for tool calls | speaker=agent with tool_calls; child observation = speaker=tool with tool_results |
| `Score` annotations | not converted (Langfuse-side scoring, not our Detection model) |

### 4.3 Defaulting

Like LangSmith: principal_id / auth_scope / tenant_id default via `_downgrade()`.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `LangfuseReplayer` extends `ReplayAdapterBase` | isinstance |
| 2 | `replay(jsonl_path)` yields valid TraceEvents | test |
| 3 | Trace + Observations tree correctly flattened in order | test |
| 4 | Provenance mapping correct | test |
| 5 | `SchemaDowngradeWarning` emitted for missing fields | test |
| 6 | Coverage ≥85% on `langfuse.py` | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **Langfuse data model is observation-based, not run-based.** Observations have parent IDs forming a tree.
- **`Score` annotations are NOT converted to Detections** for Phase 1 (per overview §7 deferral). Add `--preserve-source-scores` in Phase 2 if needed.
- **`langfuse>=2.0` Python SDK schema is documented** — but JSONL exports from older Langfuse versions may differ. Test against the latest export format.
- **Real fixture** — use a public Langfuse demo or anonymize a real export. Don't synthesize.
