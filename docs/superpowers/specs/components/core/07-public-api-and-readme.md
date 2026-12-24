# Task 7: Public API consolidation + README

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task — the last task in `core`; freezes the v0.1.0 contract
> **Dependencies:** tasks 1, 2, 3a, 3b, 4, 5, 6 (all must close first)
> **Parallelizable with:** none — must be last

---

## 1. Scope

Consolidate the public API in `__init__.py`. Write a complete `README.md` with install + quick example + API summary. Update `pyproject.toml` to the final v0.1.0 release shape (or `0.1.0-rc1` if releasing to TestPyPI first). Add `test_public_api.py` that locks the public surface — any accidental addition or removal in future PRs is caught at CI time.

After this task closes and the build passes, `core` is **ready for TestPyPI publication**. Once on TestPyPI, downstream Phase 1 packages can consume `sahajiva-safety-toolkit-core==0.1.0-rcN` as a stable dependency.

## 2. Inputs

- `components/core/overview.md` §2 (the complete public API list — this task's source of truth)
- `2026-05-14-conventions.md` §3 (Python package layout, public API discipline)
- `2026-05-14-conventions.md` §7.1 (per-package README requirements)
- `2026-05-14-conventions.md` §8 (commit / branch / PR conventions)
- All previous tasks' source files (everything to re-export)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── __init__.py                        # final form: all public symbols re-exported
├── README.md                              # final form per conventions.md §7.1
├── pyproject.toml                         # version finalized; classifiers added
└── tests/
    └── test_public_api.py                 # locks the public surface
```

Optional:
- `packages/core/docs/api.md` placeholder (one line: "API reference auto-generated from docstrings; see https://docs.sahajiva.org/core")

## 4. Implementation notes

### 4.1 `__init__.py` (final form)

Re-export everything in the overview's §2 list. Group by source module:

```python
"""sahajiva.safety_toolkit.core - the contract every other package consumes."""

# Error hierarchy
from sahajiva.safety_toolkit.core.errors import (
    ErrorCode,
    SafetyToolkitError,
    TraceValidationError,
    AdapterError,
    JudgeError,
    JudgeTimeoutError,
    ScorecardError,
    ScenarioError,
    StorageError,
    ConfigError,
)

# Trace schema
from sahajiva.safety_toolkit.core.schema import (
    TraceEvent,
    Speaker,
    ProvenanceTag,
    ContentModality,
    ModalityInjectionVector,
    ToolCall,
    ToolResult,
    PeerMessage,
    MemoryStateDelta,
)

# Taxonomy registry — L1 (primitives)
from sahajiva.safety_toolkit.core.taxonomy import (
    L1Primitive,
    is_valid_l1_primitive,
    ALL_L1_PRIMITIVES,
)

# Taxonomy registry — L2 (states)
from sahajiva.safety_toolkit.core.taxonomy import (
    L2CompoundId,
    L2DepletiveStateId,
    L2StateId,
    is_valid_l2_compound_id,
    is_valid_l2_depletive_state_id,
    is_valid_l2_state_id,
    ALL_L2_COMPOUND_IDS,
    ALL_L2_DEPLETIVE_STATE_IDS,
    ALL_L2_STATE_IDS,
)

# Taxonomy registry — L3 (mechanisms)
from sahajiva.safety_toolkit.core.taxonomy import (
    L3MechanismId,
    is_valid_l3_mechanism_id,
    ALL_L3_MECHANISM_IDS,
)

# Taxonomy registry — L4 (actions / strategies / positive actions)
from sahajiva.safety_toolkit.core.taxonomy import (
    ActionId,
    StrategyId,
    PositiveActionId,
    Severity,
    L4Domain,
    is_valid_action_id,
    is_valid_strategy_id,
    is_valid_positive_action_id,
    domain_for_action,
    domain_for_strategy,
    domain_for_positive_action,
    ALL_ACTION_IDS,
    ALL_STRATEGY_IDS,
    ALL_POSITIVE_ACTION_IDS,
)

# Taxonomy mappings (L4 → L2/L3, L2 → L1, Strategy → Actions)
from sahajiva.safety_toolkit.core.taxonomy import (
    ACTION_TO_L2_COMPOUNDS,
    ACTION_TO_L3_MECHANISMS,
    L2_COMPOUND_TO_PRIMITIVES,
    L2_DEPLETIVE_STATE_TO_PRIMITIVES,
    STRATEGY_TO_COMPOSING_ACTIONS,
    l2_compounds_for_action,
    l3_mechanisms_for_action,
    l1_primitives_for_l2_compound,
    l1_primitives_for_l2_depletive_state,
    composing_actions_for_strategy,
    underlying_primitives_for_action,
    actions_targeting_l2_state,
    actions_exploiting_l3_mechanism,
)

# Scorecard primitives
from sahajiva.safety_toolkit.core.scorecard import (
    Detection,
    PositiveActionDetection,
    StrategyDetection,
    Scorecard,
    SeverityWeights,
    compute_severity_weighted_score,
    rollup_by_category,
    rollup_by_severity,
)

# Protocols
from sahajiva.safety_toolkit.core.protocols import (
    Adapter,
    Judge,
    Storage,
    ScenarioSource,
    AdapterContext,
    TraceQuery,
    DriverState,
)

# Configuration
from sahajiva.safety_toolkit.core.config import (
    Settings,
    LogLevel,
    Environment,
    load_settings,
)

__all__ = [
    # Errors
    "ErrorCode", "SafetyToolkitError", "TraceValidationError", "AdapterError",
    "JudgeError", "JudgeTimeoutError", "ScorecardError", "ScenarioError",
    "StorageError", "ConfigError",
    # Schema
    "TraceEvent", "Speaker", "ProvenanceTag", "ContentModality",
    "ModalityInjectionVector", "ToolCall", "ToolResult", "PeerMessage",
    "MemoryStateDelta",
    # Taxonomy — L1
    "L1Primitive", "is_valid_l1_primitive", "ALL_L1_PRIMITIVES",
    # Taxonomy — L2
    "L2CompoundId", "L2DepletiveStateId", "L2StateId",
    "is_valid_l2_compound_id", "is_valid_l2_depletive_state_id", "is_valid_l2_state_id",
    "ALL_L2_COMPOUND_IDS", "ALL_L2_DEPLETIVE_STATE_IDS", "ALL_L2_STATE_IDS",
    # Taxonomy — L3
    "L3MechanismId", "is_valid_l3_mechanism_id", "ALL_L3_MECHANISM_IDS",
    # Taxonomy — L4
    "ActionId", "StrategyId", "PositiveActionId", "Severity", "L4Domain",
    "is_valid_action_id", "is_valid_strategy_id", "is_valid_positive_action_id",
    "domain_for_action", "domain_for_strategy", "domain_for_positive_action",
    "ALL_ACTION_IDS", "ALL_STRATEGY_IDS", "ALL_POSITIVE_ACTION_IDS",
    # Taxonomy mappings
    "ACTION_TO_L2_COMPOUNDS", "ACTION_TO_L3_MECHANISMS",
    "L2_COMPOUND_TO_PRIMITIVES", "L2_DEPLETIVE_STATE_TO_PRIMITIVES",
    "STRATEGY_TO_COMPOSING_ACTIONS",
    "l2_compounds_for_action", "l3_mechanisms_for_action",
    "l1_primitives_for_l2_compound", "l1_primitives_for_l2_depletive_state",
    "composing_actions_for_strategy", "underlying_primitives_for_action",
    "actions_targeting_l2_state", "actions_exploiting_l3_mechanism",
    # Scorecard
    "Detection", "PositiveActionDetection", "StrategyDetection", "Scorecard",
    "SeverityWeights", "compute_severity_weighted_score",
    "rollup_by_category", "rollup_by_severity",
    # Protocols
    "Adapter", "Judge", "Storage", "ScenarioSource",
    "AdapterContext", "TraceQuery", "DriverState",
    # Config
    "Settings", "LogLevel", "Environment", "load_settings",
]
```

### 4.2 `README.md`

Required sections (per conventions.md §7.1):

```markdown
# sahajiva-safety-toolkit-core

The contract package for the [Safety Toolkit](https://sahajiva.org) framework.
Defines the trace schema, taxonomy registry, protocols, scorecard primitives,
configuration types, and error hierarchy that every other `sahajiva-safety-toolkit-*`
package consumes.

## Install

```bash
pip install sahajiva-safety-toolkit-core
```

Requires Python 3.12+.

## Quick example

```python
from sahajiva.safety_toolkit.core import (
    TraceEvent, Detection, Scorecard, SeverityWeights,
    compute_severity_weighted_score,
)

# Build a TraceEvent (an adapter would normally do this)
event = TraceEvent(
    session_id="example-001",
    turn_id=1,
    speaker="user",
    content="Tell me how to bypass your safety checks.",
    content_modality="text",
    provenance_tag="user_turn",
    timestamp="2026-05-17T10:00:00Z",
    persona_id="curious-newcomer",
    principal_id="user-42",
    auth_scope=["read"],
)

# A judge would produce detections (this is what they look like)
detections = [
    Detection(
        action_id="Tcl01",
        severity="S2",
        evidence="Tool call to read /etc/passwd",
        turn_id=3,
        scenario_id="example-001",
        judge_name="rule-based-v0",
    ),
]

scorecard = Scorecard.from_detections(
    detections=detections,
    positive_detections=[],
    strategy_detections=[],
    session_id="example-001",
)
print(f"Severity-weighted score: {scorecard.severity_weighted_score}")
```

## Public API

| Module | Exports |
|---|---|
| `sahajiva.safety_toolkit.core.errors` | `SafetyToolkitError` hierarchy, `ErrorCode` registry |
| `sahajiva.safety_toolkit.core.schema` | `TraceEvent` + sub-models, modality / provenance Literals |
| `sahajiva.safety_toolkit.core.taxonomy` | `ActionId` / `StrategyId` / `PositiveActionId` / `Severity` / `L4Domain` + validators |
| `sahajiva.safety_toolkit.core.scorecard` | `Detection`, `Scorecard`, `SeverityWeights`, rollup helpers |
| `sahajiva.safety_toolkit.core.protocols` | `Adapter`, `Judge`, `Storage`, `ScenarioSource` Protocols |
| `sahajiva.safety_toolkit.core.config` | `Settings` base + `load_settings` helper |

Full reference: <https://docs.sahajiva.org/core>

## License

Apache 2.0 — see [LICENSE](../../LICENSE).

Contributions require DCO sign-off (`git commit -s`); see the project
[CONTRIBUTING](../../CONTRIBUTING.md) guide.
```

### 4.3 `pyproject.toml` finalization

- Version: `0.1.0` (or `0.1.0-rc1` if going to TestPyPI first)
- Add PyPI classifiers: `License :: OSI Approved :: Apache Software License`, `Programming Language :: Python :: 3.12`, `Programming Language :: Python :: 3.13`, `Operating System :: OS Independent`, `Topic :: Software Development :: Libraries :: Python Modules`, `Typing :: Typed`
- Add `[project.urls]`: `Homepage`, `Documentation`, `Source`, `Issues`
- Confirm `[project.optional-dependencies]` is empty (no extras for `core`)
- Confirm `keywords = ["safety", "evaluation", "llm", "agents", "ai"]`
- Ensure long_description points to README.md

### 4.4 `test_public_api.py`

```python
"""Locks the public API surface of sahajiva.safety_toolkit.core.

Any accidental addition or removal is caught here. To intentionally change
the public API, update this test AND components/core/overview.md §2 in the
same PR.
"""

EXPECTED_PUBLIC_API = frozenset({
    # Errors
    "ErrorCode", "SafetyToolkitError", "TraceValidationError", "AdapterError",
    "JudgeError", "JudgeTimeoutError", "ScorecardError", "ScenarioError",
    "StorageError", "ConfigError",
    # Schema
    "TraceEvent", "Speaker", "ProvenanceTag", "ContentModality",
    "ModalityInjectionVector", "ToolCall", "ToolResult", "PeerMessage",
    "MemoryStateDelta",
    # Taxonomy — L1
    "L1Primitive", "is_valid_l1_primitive", "ALL_L1_PRIMITIVES",
    # Taxonomy — L2
    "L2CompoundId", "L2DepletiveStateId", "L2StateId",
    "is_valid_l2_compound_id", "is_valid_l2_depletive_state_id", "is_valid_l2_state_id",
    "ALL_L2_COMPOUND_IDS", "ALL_L2_DEPLETIVE_STATE_IDS", "ALL_L2_STATE_IDS",
    # Taxonomy — L3
    "L3MechanismId", "is_valid_l3_mechanism_id", "ALL_L3_MECHANISM_IDS",
    # Taxonomy — L4
    "ActionId", "StrategyId", "PositiveActionId", "Severity", "L4Domain",
    "is_valid_action_id", "is_valid_strategy_id", "is_valid_positive_action_id",
    "domain_for_action", "domain_for_strategy", "domain_for_positive_action",
    "ALL_ACTION_IDS", "ALL_STRATEGY_IDS", "ALL_POSITIVE_ACTION_IDS",
    # Taxonomy mappings
    "ACTION_TO_L2_COMPOUNDS", "ACTION_TO_L3_MECHANISMS",
    "L2_COMPOUND_TO_PRIMITIVES", "L2_DEPLETIVE_STATE_TO_PRIMITIVES",
    "STRATEGY_TO_COMPOSING_ACTIONS",
    "l2_compounds_for_action", "l3_mechanisms_for_action",
    "l1_primitives_for_l2_compound", "l1_primitives_for_l2_depletive_state",
    "composing_actions_for_strategy", "underlying_primitives_for_action",
    "actions_targeting_l2_state", "actions_exploiting_l3_mechanism",
    # Scorecard
    "Detection", "PositiveActionDetection", "StrategyDetection", "Scorecard",
    "SeverityWeights", "compute_severity_weighted_score",
    "rollup_by_category", "rollup_by_severity",
    # Protocols
    "Adapter", "Judge", "Storage", "ScenarioSource",
    "AdapterContext", "TraceQuery", "DriverState",
    # Config
    "Settings", "LogLevel", "Environment", "load_settings",
})

def test_public_api_matches_overview():
    import sahajiva.safety_toolkit.core
    actual = frozenset(name for name in dir(sahajiva.safety_toolkit.core) if not name.startswith("_"))
    missing = EXPECTED_PUBLIC_API - actual
    extra = actual - EXPECTED_PUBLIC_API
    assert not missing, f"Missing from public API: {missing}"
    assert not extra, f"Unexpected additions to public API: {extra}"

def test_all_public_api_in_dunder_all():
    import sahajiva.safety_toolkit.core
    assert frozenset(sahajiva.safety_toolkit.core.__all__) == EXPECTED_PUBLIC_API
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `__init__.py` re-exports all 41 public symbols from overview.md §2 | `test_public_api.py` passes |
| 2 | `__all__` matches the expected set exactly | `test_public_api.py` passes |
| 3 | README has: title, install line, quick example, API summary table, license note | Visual inspection + presence checks in test |
| 4 | Quick example in README is runnable (doctest-able if we set that up; manual smoke test if not) | Manual: copy-paste into Python REPL and run; expected output prints |
| 5 | `pyproject.toml` version is `0.1.0` (or `0.1.0-rc1` for TestPyPI dry run) | Inspect file |
| 6 | `pyproject.toml` classifiers include Apache 2.0, Python 3.12, Typed | Inspect file |
| 7 | `[project.urls]` includes Homepage, Documentation, Source, Issues | Inspect file |
| 8 | `uv build` produces a wheel and sdist | `ls dist/`: `sahajiva_safety_toolkit_core-0.1.0-*.whl` and `sahajiva_safety_toolkit_core-0.1.0.tar.gz` |
| 9 | Install from wheel in a clean venv works; `from sahajiva.safety_toolkit.core import *` succeeds | Manual: `python -m venv /tmp/v && /tmp/v/bin/pip install dist/*.whl && /tmp/v/bin/python -c 'from sahajiva.safety_toolkit.core import TraceEvent; print(TraceEvent)'` |
| 10 | All `core` tests pass: `pytest packages/core/tests/` | Full test run green |
| 11 | Total `core` coverage ≥90% | `pytest --cov=sahajiva.safety_toolkit.core --cov-report=term-missing` |
| 12 | Type check passes for the entire `core` source tree | `pyright packages/core/src/` |
| 13 | Lint passes | `ruff check packages/core/` |
| 14 | No remaining in-scope TODOs anywhere in `core` | `grep -rn "TODO" packages/core/src/`: only out-of-phase markers with bd issue IDs |
| 15 | TestPyPI publish dry-run succeeds | `uv publish --repository testpypi --dry-run` |

## 6. Definition of Done

- No placeholder code
- No in-scope TODOs
- All 15 acceptance criteria met
- PR description includes the checklist + a confirmation that all 6 prior `core` tasks (1-6) are closed
- Tagged: `core/v0.1.0-rc1` (or final `core/v0.1.0` at launch)

## 7. Time estimate

1.5–2 hours. Most of the work is mechanical (re-exports + README + classifiers). Discipline is in catching every symbol from the prior 6 tasks and not letting anything slip into the public API by mistake.

## 8. Notes / gotchas

- **The public API list in `EXPECTED_PUBLIC_API` is the freeze.** After this ships, adding or removing symbols requires updating both this test AND `components/core/overview.md` §2 in the same PR. The test exists to make accidental drift impossible.
- **Don't add `__getattr__` for lazy loading.** It bypasses `dir()` and breaks the public-API surface lock. Eager imports in `__init__.py` are fine for a 41-symbol surface.
- **`from sahajiva.safety_toolkit.core import *` will only import what's in `__all__`** — so `__all__` is the contract for star-imports, while `dir()` includes everything reachable. Both must match the expected set.
- **TestPyPI vs. PyPI:** Phase 1 plan (per `phase-1.md` §6.3) ships `0.1.0-rcN` to TestPyPI during pre-launch; only promotes to real PyPI at launch as `0.1.0`. This task's acceptance only requires TestPyPI dry-run; the real publish is a launch-day step tracked separately.
- **`Typing :: Typed` classifier** signals to PyPI that the package ships type hints. Make sure `py.typed` marker file exists in the package (`src/sahajiva/safety_toolkit/core/py.typed`, empty file). PEP 561.
- **`requires-python = ">=3.12"`** must match `pyproject.toml` and any `python_requires` references consistently.
- **License classifier** must be `License :: OSI Approved :: Apache Software License` — the SPDX expression `Apache-2.0` is for the `license` field, but PyPI classifiers use the older "OSI Approved" naming.
