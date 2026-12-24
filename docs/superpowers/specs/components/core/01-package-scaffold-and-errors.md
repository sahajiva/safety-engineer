# Task 1: Package scaffold + error hierarchy

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task; foundation for all other `core` tasks
> **Dependencies:** none
> **Parallelizable with:** none — must be first

---

## 1. Scope

Set up the `packages/core/` skeleton (pyproject.toml, src layout, namespace package wiring, tests scaffold, lint/type config). Implement the `SafetyToolkitError` hierarchy and the `ErrorCode` registry. After this task, the package exists, builds, and installs — but exports only the error types.

This is the first task in `core`. Every subsequent task adds to this scaffold without restructuring it.

## 2. Inputs

- `2026-05-14-conventions.md` §3 (Python package layout, naming)
- `2026-05-14-conventions.md` §9 (error handling — custom hierarchy from `core.errors`)
- `2026-05-14-tech-stack.md` §4.1 (Python tooling: uv, ruff, pyright, pytest)
- `2026-05-14-design-principles.md` §11 (error propagation — `error_code`, `request_id`, etc.)
- `components/core/overview.md` §2 (the symbols this task is responsible for in §2: `SafetyToolkitError`, `TraceValidationError`, `AdapterError`, `JudgeError`, `JudgeTimeoutError`, `ScorecardError`, `ScenarioError`, `StorageError`, `ConfigError`, `ErrorCode`)

## 3. Outputs (files created or modified)

```
packages/core/
├── pyproject.toml                         # package metadata + deps + tool config
├── README.md                              # one-paragraph placeholder; finalized in task 7
├── src/
│   └── sahajiva/safety_toolkit/                   # namespace package — NO __init__.py
│       └── core/
│           ├── __init__.py                # initial: re-export errors only
│           ├── errors.py                  # error hierarchy + ErrorCode registry
│           └── _internal/
│               └── __init__.py            # marker only
└── tests/
    ├── conftest.py                        # shared pytest fixtures
    └── test_errors.py                     # test the error hierarchy
```

Optional: `packages/core/docs/api.md` placeholder (one line — generated later).

## 4. Implementation notes

### 4.1 `pyproject.toml`

- Name: `sahajiva-safety-toolkit-core`
- Version: `0.1.0` (will tag as `0.0.1` during dev; bump to `0.1.0` for launch)
- License: Apache-2.0 (use SPDX expression)
- Python: `>=3.12`
- Dependencies: `pydantic>=2.0`, `pydantic-settings>=2.0`, `typing-extensions>=4.10`
- Dev dependencies (PEP 735 dependency groups): `pytest`, `pytest-cov`, `ruff`, `pyright`
- Build system: `hatchling` (default for uv-managed packages)
- Tool config: `[tool.ruff]` and `[tool.pyright]` configured per conventions.md §4.1
- Inherits from workspace `pyproject.toml` for shared config where possible

### 4.2 Error hierarchy (`errors.py`)

Required classes:
- `SafetyToolkitError` (root) — base; carries `error_code: ErrorCode` attribute, optional structured kwargs that become attributes
- `TraceValidationError(SafetyToolkitError)` — raised when a trace fails schema validation
- `AdapterError(SafetyToolkitError)` — base for adapter-layer errors
- `JudgeError(SafetyToolkitError)` — base for judge-layer errors
- `JudgeTimeoutError(JudgeError)` — judge exceeded budget
- `ScorecardError(SafetyToolkitError)` — base for scorecard errors
- `ScenarioError(SafetyToolkitError)` — base for scenario errors
- `StorageError(SafetyToolkitError)` — base for storage errors
- `ConfigError(SafetyToolkitError)` — base for config errors

Each class:
- Takes an optional `**kwargs` that gets stored as attributes
- Has a class-level `error_code` attribute (a member of the `ErrorCode` Literal)
- `__str__` includes the `error_code` for debuggability
- Docstring explains when it's raised

### 4.3 `ErrorCode` registry

A `Literal[...]` type listing all error codes used in the framework (e.g., `"E1001"`, `"E1002"`, ...). Initial codes:
- `E1001` — TraceValidationError default
- `E1002` — AdapterError default
- `E1003` — JudgeError default
- `E1004` — JudgeTimeoutError
- `E1005` — ScorecardError default
- `E1006` — ScenarioError default
- `E1007` — StorageError default
- `E1008` — ConfigError default

Each specific error class can override with a more specific code as the framework grows. Additions to `ErrorCode` are additive only (per design-principles.md §6.1).

### 4.4 Test scaffolding

- `conftest.py`: no fixtures yet (added in later tasks); just establish the file exists
- `test_errors.py`: tests for each error class:
  - Can be instantiated with no args
  - Can be instantiated with `**kwargs` that become attributes
  - Each has the correct `error_code`
  - `str(err)` includes the `error_code`
  - `from sahajiva.safety_toolkit.core.errors import ErrorCode` works
  - Subclass relationships hold (`isinstance(JudgeTimeoutError(...), JudgeError)`)

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pyproject.toml` valid, license = Apache-2.0, deps as listed | `uv lock` succeeds; `uv build` produces a wheel |
| 2 | Package installable in a clean venv | `pip install dist/sahajiva_safety_toolkit_core-*.whl` succeeds |
| 3 | `from sahajiva.safety_toolkit.core.errors import SafetyToolkitError` works | Python REPL test |
| 4 | All 9 error classes import and instantiate | `test_errors.py` |
| 5 | Each error class has `error_code` attribute matching the registry | `test_errors.py` |
| 6 | `str(err)` includes the error code | `test_errors.py` |
| 7 | Subclass relationships correct (e.g., `JudgeTimeoutError` is-a `JudgeError` is-a `SafetyToolkitError`) | `test_errors.py` |
| 8 | `from sahajiva.safety_toolkit.core.errors import ErrorCode` works; ErrorCode is a Literal of all codes | `test_errors.py` |
| 9 | Test coverage ≥90% on `errors.py` | `pytest --cov=sahajiva.safety_toolkit.core.errors` |
| 10 | Type-check passes | `pyright src/` |
| 11 | Lint passes | `ruff check src/ tests/` |
| 12 | `sahajiva/safety_toolkit/__init__.py` does NOT exist (namespace package) | `ls src/sahajiva/safety_toolkit/` shows no `__init__.py` |

## 6. Definition of Done (per `implementation-overview.md` §8)

- No placeholder code in production paths (no `pass`-bodies, no `NotImplementedError` for in-scope code, no hardcoded fake responses)
- No in-scope TODOs in the source files
- All 12 acceptance criteria above met
- PR description includes the checklist with each criterion ticked

## 7. Time estimate

1.5–2 hours of focused work. ~150 LOC of source + ~150 LOC of tests.

## 8. Notes / gotchas

- **Namespace package, not regular package.** No `__init__.py` directly under `sahajiva/safety_toolkit/`. PEP 420 namespace packages let multiple repos contribute sub-modules under `sahajiva.safety_toolkit.*`. If you accidentally create `src/sahajiva/safety_toolkit/__init__.py`, downstream packages will break in subtle ways.
- **Don't add behavior to error classes.** Errors are data carriers + `error_code` markers. No methods beyond `__init__`, `__str__`, `__repr__`. Per design-principles.md §10.2.
- **`ErrorCode` strings are immutable forward** (per design-principles.md §10.5). Once an `error_code` ships in v0.1.0, it can never be renamed or repurposed.
- **No `print()` or logging in error classes.** Errors are raised; the caller decides whether to log.
