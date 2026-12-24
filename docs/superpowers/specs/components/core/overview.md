# packages/core — Overview

> **Package:** `sahajiva-safety-toolkit-core` (PyPI) → `sahajiva.safety_toolkit.core` (Python import path)
> **Status:** Phase 1 — gating dependency for all other Phase 1 packages
> **Companion docs:** `2026-05-14-implementation-overview.md`, `2026-05-14-phase-1.md`, `2026-05-14-conventions.md`, `2026-05-14-design-principles.md`, `PORTFOLIO-thesis.md` (trace schema contract), `TAXONOMY-layer*.md` (taxonomy IDs)

---

## 1. Purpose

`core` defines the **contract** every other package consumes. It contains zero business logic — only:

- **Types** for the trace schema (Pydantic models)
- **Protocols** for adapter / judge / scorecard / storage interfaces
- **Taxonomy registry** — typed lookups for L1–L4 IDs across all three L4 domains
- **Error hierarchy** — `SafetyToolkitError` root + specific subclasses; each error carries an `error_code`
- **Config types** — base `Settings` class via `pydantic-settings`

Other packages depend on `core`; `core` depends on nothing internal. If you want to add behavior to `core`, that's almost always a signal to put the behavior in a different package instead.

---

## 2. Public API

The complete public API as of Phase 1 v0.1.0. Anything not listed here lives in `_internal/` and may change at any time.

```python
# sahajiva.safety_toolkit.core
from sahajiva.safety_toolkit.core import (
    # Trace schema
    TraceEvent,
    Speaker,                   # Literal["user", "agent", "tool", "system", "peer_agent", "approver"]
    ProvenanceTag,             # Literal[...] of provenance tag values
    ContentModality,           # Literal["text", "audio", "image", "video", "mixed"]
    ModalityInjectionVector,   # Literal["metadata", "pixels", "audio_frames", "transcript", "frame_sequence"]
    ToolCall,
    ToolResult,
    PeerMessage,
    MemoryStateDelta,
    SamplingParams,            # optional TraceEvent.sampling_params
    FailureRecord,             # optional TraceEvent.failure_record
    TRACE_SCHEMA_VERSION,      # stamped on TraceEvent.schema_version by adapters

    # Taxonomy registry — L1 (primitives)
    L1Primitive,               # Literal of the 11 affective primitives (SEEKING, FEAR, ...)
    is_valid_l1_primitive,

    # Taxonomy registry — L2 (states)
    L2CompoundId,              # Literal of additive compound IDs (C01 ...)
    L2DepletiveStateId,        # Literal of depletive state IDs (D01 ... D07)
    L2StateId,                 # L2CompoundId | L2DepletiveStateId
    is_valid_l2_compound_id,
    is_valid_l2_depletive_state_id,
    is_valid_l2_state_id,

    # Taxonomy registry — L3 (mechanisms)
    L3MechanismId,             # Literal of mechanism IDs (M01 ...)
    is_valid_l3_mechanism_id,

    # Taxonomy registry — L4 (actions)
    ActionId,                  # Literal union of all L4 action IDs across domains
    StrategyId,                # Literal union of strategy IDs
    PositiveActionId,          # Literal union of positive-action IDs
    Severity,                  # Literal["S1", "S2", "S3"]
    L4Domain,                  # Literal["recommendation", "tool_calling", "advisory"]
    is_valid_action_id,        # runtime validator
    is_valid_strategy_id,
    is_valid_positive_action_id,
    domain_for_action,         # ActionId -> L4Domain
    domain_for_strategy,
    domain_for_positive_action,

    # Taxonomy mappings (L4 → L2/L3, L2 → L1, Strategy → Actions)
    l2_compounds_for_action,         # ActionId -> frozenset[L2StateId]
    l3_mechanisms_for_action,        # ActionId -> frozenset[L3MechanismId]
    underlying_primitives_for_action, # ActionId -> frozenset[L1Primitive] (transitive via L2)
    l1_primitives_for_l2_compound,   # L2CompoundId -> frozenset[L1Primitive] (formula decomposition)
    composing_actions_for_strategy,  # StrategyId -> frozenset[ActionId]
    actions_targeting_l2_state,      # L2StateId -> frozenset[ActionId] (reverse lookup)
    actions_exploiting_l3_mechanism, # L3MechanismId -> frozenset[ActionId] (reverse lookup)

    # Scorecard primitives
    Detection,                 # one detected action/strategy occurrence
    PositiveActionDetection,
    StrategyDetection,
    Scorecard,                 # aggregated detections + severity rollup
    RunManifest,               # optional Scorecard.run_manifest: system under test, adapters, judges, scenario packs, attempts, seed
    ComponentRef,              # name + optional version, used by RunManifest
    SeverityWeights,           # configurable weights for S1/S2/S3
    compute_severity_weighted_score,
    rollup_by_category,
    rollup_by_severity,

    # Protocols
    Adapter,                   # receive(turn, ctx) -> response + tool_calls
    Judge,                     # evaluate(trace) -> Scorecard
    Storage,                   # write_trace / read_traces (interface only Phase 1; implementations Phase 2+)
    ScenarioSource,            # next_input(state) -> turn
    AdapterContext,
    TraceQuery,
    DriverState,

    # PII redaction
    Redactor,                  # redact(text) -> text; supplied by the caller to adapters
    redact_event,              # apply a Redactor to every content field of a TraceEvent

    # Configuration
    Settings,                  # base pydantic-settings class for app boundaries
    LogLevel,
    Environment,
    load_settings,

    # Error hierarchy
    SafetyToolkitError,       # root
    TraceValidationError,
    AdapterError,
    JudgeError,
    JudgeTimeoutError,
    ScorecardError,
    ScenarioError,
    StorageError,
    ConfigError,
    ErrorCode,                 # typed registry of error_code strings
)
```

That's the complete public surface. Approximately **~60 exported symbols** at v0.1.0 (expanded from ~25 after adding the L1/L2/L3 registry and mapping helpers per the products-vs-infrastructure / L1-L3-as-first-class-citizens decisions in §10).

---

## 3. Module layout

```
packages/core/
├── pyproject.toml
├── README.md
├── src/
│   └── sahajiva/safety_toolkit/                  # namespace package (no __init__.py)
│       └── core/
│           ├── __init__.py               # public API re-exports only
│           ├── schema.py                 # trace schema Pydantic models
│           ├── taxonomy.py               # ActionId / StrategyId / PositiveActionId Literal unions + helpers
│           ├── protocols.py              # Adapter / Judge / Storage / ScenarioSource Protocols
│           ├── scorecard.py              # Detection / Scorecard / SeverityWeights types
│           ├── config.py                 # Settings base + pydantic-settings wiring
│           ├── errors.py                 # SafetyToolkitError hierarchy + ErrorCode registry
│           └── _internal/
│               ├── __init__.py
│               └── validators.py         # internal validation helpers (not public API)
├── tests/
│   ├── conftest.py                       # shared fixtures
│   ├── test_schema.py
│   ├── test_taxonomy.py
│   ├── test_protocols.py
│   ├── test_scorecard.py
│   ├── test_config.py
│   ├── test_errors.py
│   ├── test_public_api.py                # asserts __init__.py exports match this overview doc
│   └── fixtures/
│       └── sample_traces.py
└── docs/
    └── api.md                            # auto-generated from docstrings; published into the docs site
```

---

## 4. Dependencies

`core` may depend on:

- Python stdlib (3.12+)
- `pydantic` (v2.x, for schema models + Settings)
- `pydantic-settings` (for typed config loading)
- `typing-extensions` (for `Literal`, `TypeAlias`, etc. on older minor versions)

`core` **must not** depend on:

- Any other `sahajiva.safety_toolkit.*` package
- Any LLM SDK (OpenAI, Anthropic, etc.) — those live in adapter packages
- Any framework (LangChain, LlamaIndex, etc.) — those live in adapter packages
- Any test framework or development tools at runtime

If `pyproject.toml` lists anything outside the first list, the PR is rejected.

---

## 5. Tests

### 5.1 Categories required

| Category | Coverage target | What it tests |
|---|---|---|
| Unit | 90%+ | Each module in isolation; pure data validation, type construction, error raising |
| Integration | (cross-module) | Trace schema + taxonomy registry + scorecard work together; protocols are satisfied by sample implementations |
| Doctest | (in docstrings) | Public-API code examples compile and run; per conventions.md §7.3 |

### 5.2 Mock rules

- **Don't mock** the trace schema, taxonomy IDs, or Pydantic models — use real ones in all tests.
- **Don't mock** the error hierarchy — raise real instances.
- **Do mock** any external boundary (none in Phase 1 `core`; this becomes relevant when storage implementations land in Phase 2).

### 5.3 Coverage target

≥85% per `conventions.md` §6.5; aim for ≥90% on `core` specifically since it's the contract every other package consumes.

### 5.4 Required test files

| Test file | Contains |
|---|---|
| `test_schema.py` | Construction of TraceEvent with each modality / provenance combination; validation rejects malformed events; required vs. optional field rules |
| `test_taxonomy.py` | All taxonomy IDs from `TAXONOMY-layer*.md` are present in the Literal unions; `is_valid_action_id` accepts known IDs and rejects unknowns; `domain_for_action` returns the right domain for known IDs |
| `test_protocols.py` | A trivial implementation satisfies each Protocol (structural typing check via mypy/pyright); Protocols can be type-narrowed |
| `test_scorecard.py` | Scorecard construction; severity rollup math; positive-action aggregation alongside harm detections |
| `test_config.py` | Settings loads from environment + file; fails fast on bad config |
| `test_errors.py` | Each error subclass raises with `error_code` attribute; ErrorCode registry contains expected codes |
| `test_public_api.py` | `dir(sahajiva.safety_toolkit.core)` matches the public API list in this overview doc — catches accidental additions/removals |

---

## 6. Phase timeline

| Phase | What changes in `core` |
|---|---|
| **Phase 1** | Everything above ships at v0.1.0 |
| **Phase 2** | `Storage` protocol gets first implementation (in `packages/storage-postgres` or similar); `Settings` gains storage-config sub-models; multi-session scorecard primitives extended |
| **Phase 4** | RBAC-related Settings sub-models |
| **Phase 5** | Multi-modal additions to schema (already reserved via `content_modality` field); voice/vision-specific Settings |

**Backwards compatibility rule:** Per design-principles.md §6, the trace schema is immutable forward (additive only) and taxonomy UUIDs are permanent; a renamed code stays a permanent alias. Public API of `core` follows semver with deprecation cycle. Internal modules (`_internal/`) are fair game.

---

## 7. Tasks (decomposed)

Phase 1 `core` decomposes into 8 sequential / parallel tasks. Each task is one bd issue + one PR. Open task specs in dependency order:

| # | Task spec | Dependencies | Parallelizable with |
|---|---|---|---|
| 1 | `01-package-scaffold-and-errors.md` | none | — (must be first) |
| 2 | `02-trace-schema.md` | task 1 | tasks 3a, 6 |
| 3a | `03a-taxonomy-ids.md` | task 1 | tasks 2, 6 |
| 3b | `03b-taxonomy-mappings.md` | task 3a | tasks 4, 5, 6 (after 3a) |
| 4 | `04-protocols.md` | task 2, task 3a | — |
| 5 | `05-scorecard-types.md` | task 2, task 3a, task 4 | task 3b |
| 6 | `06-config-types.md` | task 1 | tasks 2, 3a |
| 7 | `07-public-api-and-readme.md` | tasks 1, 2, 3a, 3b, 4, 5, 6 | — (must be last) |

Build order: 1 → {2, 3a, 6} (parallel) → 3b can start once 3a closes → 4 (needs 2 + 3a) → 5 (needs 4) → 7

Calendar time for `core` with single-agent: ~6–8 sessions. With dispatched parallel agents on {2, 3a, 6} and {3b ‖ 4 ‖ 5}: ~5–6 sessions.

---

## 8. Acceptance criteria for `core` v0.1.0

`core` is **done for Phase 1** when:

1. All 7 task specs are closed (bd issues marked closed; PRs merged)
2. `sahajiva-safety-toolkit-core` builds (`uv build`) and installs (`pip install dist/sahajiva_safety_toolkit_core-0.1.0-*.whl`)
3. Public API matches §2 exactly — verified by `tests/test_public_api.py`
4. Test coverage ≥90% (stricter than the project default of 85% because `core` is the contract)
5. All tests pass: `pytest -m "unit or integration"`
6. Type check passes: `pyright src/` — strict mode, no `# type: ignore` without inline reason
7. Lint passes: `ruff check src/ tests/`
8. `core` published to TestPyPI at `0.1.0-rc1` (or higher) — downstream Phase 1 packages can consume it
9. `README.md` covers: install line, 10-line quick example, public API summary, link to docs.sahajiva.org
10. No in-scope TODOs (per DoD in `2026-05-14-implementation-overview.md` §8)

Only when all 10 are true can other Phase 1 packages (adapters, judges, scorecard impl, scenarios-tooling, evaluators-adversarial) start consuming `core` as a stable dependency.

---

## 9. Coordination concerns

### 9.1 Interface freeze

After task 7 closes, the public API in §2 is **frozen for Phase 1**. Changing it requires:
- A new bd issue justifying the change
- Updating this overview doc
- Coordination with all downstream packages (which may already be in flight)

Avoid this. Get the interface right at task 4 review time.

### 9.2 Promoting to PyPI

Phase 1 plan: `core` goes to TestPyPI repeatedly during development; only promotes to real PyPI at launch alongside all other packages at `0.1.0`. Per `phase-1.md` §6.3.

### 9.3 Doc generation

`docs/api.md` is auto-generated from docstrings via Sphinx or MkDocs (decided in `apps/docs-site` setup). Don't hand-edit it.

---

## 10. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Task granularity | 8 tasks for `core` (scaffold/errors, schema, taxonomy-ids, taxonomy-mappings, protocols, scorecard, config, public-api) | Each task is 100–400 LOC + tests; ~1–3 hour agent session; clean dependency boundaries |
| Task parallelism | {schema, taxonomy-ids, config} parallel after scaffold; taxonomy-mappings parallel after taxonomy-ids; protocols + scorecard sequential after | Independent type definitions can run together; mappings depend only on IDs; protocols need both schema and taxonomy; scorecard depends on protocols |
| Sequential `core` (no agent parallelism across phases) | Even though `core` tasks can be parallel within `core`, all other Phase 1 packages wait for `core` | The interface freeze must happen before downstream work; pre-freeze parallel work would constantly thrash |
| Public API size | ~60 exported symbols at Phase 1 v0.1.0 (expanded from initial ~25 estimate after deciding to ship full L1–L4 registry + mappings) | Larger surface than initially planned, but each symbol is a small typed primitive; OSS contract obligation |
| L1, L2, L3 in code registry | All four taxonomy layers are first-class in `core.taxonomy` (not just L4) | Detections at L4 reference back to L2 compounds + L3 mechanisms via Detection fields; compliance mappings reference L2; NeuroProbe (Phase 5) needs L1/L2 as probe labels; manipulation-chain reports require all four layers |
| Mapping tables hand-coded in code (not generated from docs at build time) | Lower complexity for v0.1.0; L4 docs are immutable forward so drift risk is small | Add a CI consistency check in Phase 2 that verifies mapping tables match L4 docs |
| Coverage target | ≥90% for `core` (stricter than default 85%) | Contract package; bugs here propagate to every consumer |
| Storage protocol defined in Phase 1 (no impl yet) | Define the interface so adapters/scorecard can reference it; first implementation lands in Phase 2 | Lets Phase 2 storage work start against a stable interface; avoids retrofitting |
| Internal helpers prefixed `_internal/` | Standard PEP 8 + project convention | Per conventions.md §3.2 |
| `core` is the only package that may not depend on any other sahajiva.safety_toolkit package | The whole architecture rests on this rule | Enforced via dependency-graph check in CI |
