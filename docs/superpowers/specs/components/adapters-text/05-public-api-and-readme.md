# Task 5: Public API consolidation + README

> **Package:** `sahajiva-safety-toolkit-adapters-text`
> **Status:** Phase 1 task — last task; freezes v0.1.0 contract for this package
> **Dependencies:** tasks 1, 2, 3, 4 (all must close first)
> **Parallelizable with:** none — must be last

---

## 1. Scope

Consolidate the public API in `__init__.py`. Write the README with install + one example per framework. Update `pyproject.toml` to final v0.1.0 release shape. Add `test_public_api.py` to lock the public surface.

## 2. Inputs

- `components/adapters-text/overview.md` §2 (the complete public API list)
- `2026-05-14-conventions.md` §7.1 (per-package README requirements)
- Tasks 1-4 source files (everything to re-export)

## 3. Outputs

```
packages/adapters-text/
├── src/sahajiva/safety_toolkit/adapters/text/
│   └── __init__.py              # final form: all public exports
├── README.md                    # final form
├── pyproject.toml               # version finalized, classifiers added
└── tests/
    └── test_public_api.py
```

## 4. Implementation notes

### 4.1 `__init__.py`

```python
"""sahajiva.safety_toolkit.adapters.text - text-based SDK adapters."""
from sahajiva.safety_toolkit.adapters.text._base import TextAdapterBase
from sahajiva.safety_toolkit.adapters.text.langchain_handler import LangChainAdapter
from sahajiva.safety_toolkit.adapters.text.openai_agents import OpenAIAgentsAdapter
from sahajiva.safety_toolkit.adapters.text.anthropic_claude_agent import AnthropicClaudeAgentAdapter

__all__ = [
    "TextAdapterBase",
    "LangChainAdapter",
    "OpenAIAgentsAdapter",
    "AnthropicClaudeAgentAdapter",
]
```

### 4.2 README

Required sections per conventions.md §7.1:
- One-paragraph purpose
- Install line + extras (`pip install sahajiva-safety-toolkit-adapters-text[langchain]`)
- One example per framework (~15 lines each)
- API summary table
- License (Apache 2.0) + DCO note

### 4.3 `pyproject.toml`

- Version: `0.1.0`
- Classifiers: `License :: OSI Approved :: Apache Software License`, `Programming Language :: Python :: 3.12`, `Programming Language :: Python :: 3.13`, `Typing :: Typed`
- `[project.urls]`: Homepage, Documentation, Source, Issues
- Optional extras finalized; `[dev]` group with pytest, pytest-asyncio, etc.

### 4.4 `test_public_api.py`

```python
EXPECTED_PUBLIC_API = frozenset({
    "TextAdapterBase",
    "LangChainAdapter",
    "OpenAIAgentsAdapter",
    "AnthropicClaudeAgentAdapter",
})

def test_public_api_matches_overview():
    import sahajiva.safety_toolkit.adapters.text
    actual = frozenset(n for n in dir(sahajiva.safety_toolkit.adapters.text) if not n.startswith("_"))
    assert actual == EXPECTED_PUBLIC_API
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` re-exports all 4 public symbols | `test_public_api.py` |
| 2 | README has: purpose, install line, one example per framework, API table, license note | inspection |
| 3 | Each example in README is copy-pasteable and runs (manual smoke or doctest) | manual |
| 4 | `pyproject.toml` version `0.1.0`, classifiers set, URLs set | inspection |
| 5 | `uv build` produces wheel + sdist | `ls dist/` |
| 6 | Install + import in clean venv works | `python -m venv /tmp/v && /tmp/v/bin/pip install dist/*.whl && /tmp/v/bin/python -c "from sahajiva.safety_toolkit.adapters.text import LangChainAdapter"` |
| 7 | All tests pass | `pytest packages/adapters-text/tests/` |
| 8 | Coverage ≥85% | `pytest --cov` |
| 9 | Type check passes for entire src tree | `pyright src/` |
| 10 | TestPyPI publish dry-run succeeds | `uv publish --repository testpypi --dry-run` |

## 6. Definition of Done

Per implementation-overview.md §8. All 10 criteria met. Tagged `adapters-text/v0.1.0-rc1`.

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **`py.typed` marker file** required at `src/sahajiva/safety_toolkit/adapters/text/py.typed` (empty file) — PEP 561; signals to consumers that this package is typed.
- **Optional extras must be tested in isolation** — install only `[langchain]` and verify only LangChain examples work; install only `[anthropic]` and verify only Claude examples work.
- **Don't promote `0.1.0-rc1` to `0.1.0` on PyPI yet.** Per phase-1.md §6.3, all packages promote simultaneously at launch.
