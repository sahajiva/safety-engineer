# Task 6: Public API + README

> **Package:** `sahajiva-safety-toolkit-adapters-replay`
> **Status:** Phase 1 task — last task; freezes v0.1.0
> **Dependencies:** tasks 1-5 (all must close)
> **Parallelizable with:** none

---

## 1. Scope

Consolidate public API + README with one example per source + `pyproject.toml` finalized + `test_public_api.py`. Includes a "what data we drop" note per source (per overview §9).

## 2. Inputs

- `components/adapters-replay/overview.md` §2
- Tasks 1-5 source files
- `2026-05-14-conventions.md` §7.1

## 3. Outputs

```
packages/adapters-replay/
├── src/sahajiva/safety_toolkit/adapters/replay/
│   └── __init__.py              # final form
├── README.md                    # final
├── pyproject.toml               # version finalized, extras + classifiers
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
from sahajiva.safety_toolkit.adapters.replay._base import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.adapters.replay.langsmith import LangSmithReplayer
from sahajiva.safety_toolkit.adapters.replay.langfuse import LangfuseReplayer
from sahajiva.safety_toolkit.adapters.replay.phoenix import PhoenixReplayer
from sahajiva.safety_toolkit.adapters.replay.otel_genai import OTelGenAIReplayer

__all__ = [
    "ReplayAdapterBase",
    "SchemaDowngradeWarning",
    "LangSmithReplayer",
    "LangfuseReplayer",
    "PhoenixReplayer",
    "OTelGenAIReplayer",
]
```

### 4.2 README

Sections:
- Purpose (post-hoc evaluation of historical traces)
- Install line + extras
- One example per source (LangSmith, Langfuse, Phoenix, OTel GenAI) — ~10 lines each
- **"What data each source loses in conversion"** note per source (per overview decision log) — be honest about what's dropped
- API summary table
- License (Apache 2.0) + DCO

### 4.3 Test public API

```python
EXPECTED_PUBLIC_API = frozenset({
    "ReplayAdapterBase", "SchemaDowngradeWarning",
    "LangSmithReplayer", "LangfuseReplayer",
    "PhoenixReplayer", "OTelGenAIReplayer",
})
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` exports 6 public symbols | `test_public_api.py` |
| 2 | README has all required sections + "what data we drop" per source | inspection |
| 3 | Each README example is copy-pasteable and runs against a fixture | manual smoke |
| 4 | `pyproject.toml` version `0.1.0`, classifiers + URLs + extras set | inspection |
| 5 | `uv build` produces wheel + sdist | `ls dist/` |
| 6 | Install in clean venv works | manual |
| 7 | All tests pass | `pytest` |
| 8 | Coverage ≥85% | `pytest --cov` |
| 9 | Type check + lint pass | `pyright`, `ruff` |
| 10 | TestPyPI publish dry-run succeeds | `uv publish --dry-run` |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 criteria met. Tagged `adapters-replay/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **The "what data we drop" note** is honesty-as-feature. Replay fidelity is bounded by source corpus completeness; documenting limits builds trust.
- **`py.typed` marker file** at `src/sahajiva/safety_toolkit/adapters/replay/py.typed`.
