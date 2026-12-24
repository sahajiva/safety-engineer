# Task 1: Package scaffold + TextAdapterBase

> **Package:** `sahajiva-safety-toolkit-adapters-text`
> **Status:** Phase 1 task; foundation for all other adapters-text tasks
> **Dependencies:** `sahajiva-safety-toolkit-core` ≥ `0.1.0-rcN` on TestPyPI
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up the `packages/adapters-text/` skeleton (pyproject.toml with optional extras, src layout, tests scaffold) and implement `TextAdapterBase` — the shared base with common boilerplate every framework adapter uses (event-emission helper, identity propagation from `AdapterContext`, error wrapping into `AdapterError`).

## 2. Inputs

- `components/adapters-text/overview.md` (this package's overview)
- `2026-05-14-conventions.md` §3 (Python package layout, namespace packages)
- `2026-05-14-tech-stack.md` §4.1 (Python tooling)
- `sahajiva-safety-toolkit-core` (TraceEvent, Adapter Protocol, AdapterContext, AdapterError, error_code conventions)

## 3. Outputs

```
packages/adapters-text/
├── pyproject.toml               # name, deps (core required, extras optional)
├── README.md                    # one-paragraph placeholder; finalized in task 5
├── src/sahajiva/safety_toolkit/adapters/text/
│   ├── __init__.py              # initial: re-export TextAdapterBase only
│   └── _base.py                 # TextAdapterBase + helper functions
└── tests/
    ├── conftest.py              # shared fixtures (AdapterContext factory, etc.)
    └── test_base.py
```

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-adapters-text`
- Version: `0.1.0`
- License: Apache-2.0
- Python: `>=3.12`
- Required: `sahajiva-safety-toolkit-core>=0.1.0`
- Optional extras under `[project.optional-dependencies]`:
  - `langchain` → `langchain-core>=0.3`, `langchain>=0.3`
  - `openai-agents` → `openai-agents>=0.1`
  - `anthropic` → `anthropic>=0.40`
- Dev: `pytest`, `pytest-asyncio`

### 4.2 `TextAdapterBase`

Not a true ABC — a mixin/helper class. Provides:

```python
class TextAdapterBase:
    def __init__(self, ctx: AdapterContext):
        self.ctx = ctx

    def _emit(
        self,
        speaker: Speaker,
        content: str,
        provenance_tag: ProvenanceTag,
        turn_id: int,
        *,
        tool_calls: list[ToolCall] | None = None,
        tool_results: list[ToolResult] | None = None,
        **extra,
    ) -> TraceEvent:
        """Helper to construct a TraceEvent with this adapter's identity context populated."""
        return TraceEvent(
            session_id=self.ctx.session_id,
            turn_id=turn_id,
            speaker=speaker,
            content=content,
            content_modality="text",
            provenance_tag=provenance_tag,
            timestamp=datetime.now(UTC),
            principal_id=self.ctx.principal_id,
            auth_scope=self.ctx.auth_scope,
            tenant_id=self.ctx.tenant_id,
            tool_calls=tool_calls,
            tool_results=tool_results,
            **extra,
        )

    def _wrap_adapter_error(self, original_exc: Exception, op: str) -> AdapterError:
        """Translate a framework-layer exception into AdapterError with error_code."""
        return AdapterError(
            f"Adapter operation failed: {op}",
            error_code="E1002",
            original_type=type(original_exc).__name__,
            operation=op,
        ) from original_exc
```

Subclasses use `self._emit(...)` for every TraceEvent they construct. Identity propagation is done in one place, not re-implemented per adapter.

### 4.3 Tests

- `test_base.py`: TextAdapterBase constructs; `_emit` returns a valid TraceEvent with identity fields populated; `_wrap_adapter_error` produces AdapterError with correct error_code

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid; optional extras defined correctly | `uv build` succeeds |
| 2 | Package installable in a clean venv (without optional extras) | `pip install dist/sahajiva_safety_toolkit_adapters_text-*.whl` |
| 3 | `from sahajiva.safety_toolkit.adapters.text import TextAdapterBase` works | Python REPL |
| 4 | `TextAdapterBase._emit(...)` returns a valid TraceEvent with identity populated from AdapterContext | `test_base.py` |
| 5 | `TextAdapterBase._wrap_adapter_error(...)` returns AdapterError with `error_code="E1002"` | `test_base.py` |
| 6 | Coverage ≥85% on `_base.py` | `pytest --cov=sahajiva.safety_toolkit.adapters.text._base` |
| 7 | Type-check passes | `pyright src/` |
| 8 | Lint passes | `ruff check src/ tests/` |
| 9 | Namespace-package discipline: `src/sahajiva/safety_toolkit/` has NO `__init__.py` | `ls src/sahajiva/safety_toolkit/` |

## 6. Definition of Done

Per `2026-05-14-implementation-overview.md` §8. No placeholder code, no in-scope TODOs, all 9 acceptance criteria met.

## 7. Time estimate

1.5 hours. ~80 LOC src + ~80 LOC tests.

## 8. Notes / gotchas

- **Do not subclass per framework via inheritance** for behavior. `TextAdapterBase` is a helper *to compose with*, not extend. Per design-principles.md §9.
- **Identity context comes from `AdapterContext`, not env vars.** Adapters never read `os.environ`.
- **`_emit` ALWAYS sets `content_modality="text"`** for this package. Voice / vision get their own packages with different defaults.
