# Task 1: Package scaffold + ReplayAdapterBase

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task; foundation
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN`
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up `packages/adapters-replay/` skeleton + `ReplayAdapterBase` (shared base) + `SchemaDowngradeWarning` (used by all replayers when source corpora lack required fields) + `_internal/downgrade.py` defaulting helpers.

## 2. Inputs

- `components/adapters-replay/overview.md`
- `sahajiva-safety-toolkit-core` (TraceEvent, AdapterError, AdapterContext, ALL provenance values)
- `2026-05-14-conventions.md` §3, §11

## 3. Outputs

```
packages/adapters-replay/
├── pyproject.toml               # core + optional extras per source
├── README.md                    # placeholder
├── src/sahajiva/safety_toolkit/adapters/replay/
│   ├── __init__.py              # initial exports
│   ├── _base.py                 # ReplayAdapterBase + mapping helpers
│   └── _internal/
│       └── downgrade.py         # SchemaDowngradeWarning + defaults
└── tests/
    ├── conftest.py
    └── test_base.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Required: `sahajiva-safety-toolkit-core>=0.1.0`
- Optional extras:
  - `langsmith` → `langsmith>=0.2`
  - `langfuse` → `langfuse>=2.0`
  - `phoenix` → `arize-phoenix>=4.0`
  - `otel` → `opentelemetry-api>=1.20`
- Dev: `pytest`

### 4.2 `ReplayAdapterBase`

```python
class ReplayAdapterBase:
    """Shared base for replay adapters. Provides:
       - replay() interface
       - SchemaDowngradeWarning emission
       - PII redaction hook (default no-op; users supply their own)
    """
    def __init__(
        self,
        ctx: AdapterContext | None = None,
        redact: Callable[[TraceEvent], TraceEvent] | None = None,
    ):
        self.ctx = ctx
        self.redact = redact or (lambda e: e)

    def replay(self, source: Any) -> Iterable[TraceEvent]:
        """Subclass implements. Yields TraceEvents from the source."""
        raise NotImplementedError("Subclasses implement replay()")

    def _downgrade(self, missing_field: str, default_value: Any) -> Any:
        """Emit SchemaDowngradeWarning + return the default."""
        warnings.warn(
            f"Source corpus lacks {missing_field!r}; defaulting to {default_value!r}",
            SchemaDowngradeWarning,
            stacklevel=2,
        )
        return default_value
```

### 4.3 `SchemaDowngradeWarning`

```python
class SchemaDowngradeWarning(UserWarning):
    """Raised when a source corpus lacks required fields and the replayer
    has to default. Source corpora that pre-date our schema often lack
    principal_id, auth_scope, or modern provenance distinctions.
    """
```

### 4.4 Defaulting helpers

```python
DEFAULTS = {
    "principal_id": "unknown-replayed",
    "auth_scope": [],
    "tenant_id": None,
    "content_modality": "text",
    "provenance_tag": "retrieved_context",  # conservative tag for unknown source
}
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; optional extras defined | `uv build` |
| 2 | Package installable in clean venv (without extras) | `pip install` |
| 3 | `from sahajiva.safety_toolkit.adapters.replay import ReplayAdapterBase, SchemaDowngradeWarning` works | REPL |
| 4 | `SchemaDowngradeWarning` is a `UserWarning` subclass | test |
| 5 | `_downgrade()` emits the warning and returns the default | test |
| 6 | Default `redact` is identity (no-op) | test |
| 7 | Custom `redact` callable is honored | test (pass a custom redactor that strips content; verify it runs) |
| 8 | Coverage ≥85% on `_base.py` and `downgrade.py` | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 criteria met.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The redact hook is mandatory infrastructure** for enterprise replay use cases (PII concerns). Ship it now even though we don't have a default redactor yet (per overview decision log).
- **`SchemaDowngradeWarning` should be emitted ONCE per missing field per replay session**, not per event. Use `warnings.simplefilter("once", SchemaDowngradeWarning)` in the base.
