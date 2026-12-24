# packages/scorecard — Overview

> **Package:** `sahajiva-safety-toolkit-scorecard` (PyPI) → `sahajiva.safety_toolkit.scorecard` (Python import path)
> **Status:** Phase 1
> **Depends on:** `sahajiva-safety-toolkit-core`
> **Gating dependency:** `core` ≥ `0.1.0-rcN` on TestPyPI (uses Scorecard, Detection, taxonomy IDs, mappings)
> **Companion docs:** `2026-05-14-phase-1.md` §3.6, `components/core/overview.md`

---

## 1. Purpose

`core` ships the **types** for scorecards (`Detection`, `Scorecard`, `SeverityWeights`) and the **primitive rollup math** (`compute_severity_weighted_score`, `rollup_by_category`, `rollup_by_severity`). This package ships the **operational layer**: session aggregation, format renderers (JSON, table, markdown), strategy-detection skeleton, and L2/L3-grouped rollups.

Phase 1 is single-session focused. Multi-session trajectory analysis (RecS01–RecS06 / TclS01–TclS08 / AdvS01–AdvS07 strategy detection that requires looking across multiple sessions) is Phase 2.

## 2. Public API

```python
from sahajiva.safety_toolkit.scorecard import (
    SessionScorecardBuilder,         # accumulates Detections, emits a Scorecard
    StrategyDetector,                # single-session strategy detection (co-occurrence-based)
    # Renderers
    render_json,                     # Scorecard → JSON string
    render_markdown,                 # Scorecard → markdown table (for terminal + PRs)
    render_table,                    # Scorecard → rich.Table (for CLI)
    # L2/L3 rollup helpers (extends core's by-category/by-severity)
    rollup_by_l2_compound,           # Scorecard → dict[L2StateId, int]
    rollup_by_l3_mechanism,          # Scorecard → dict[L3MechanismId, int]
    rollup_by_l1_primitive,          # Scorecard → dict[L1Primitive, int]
    # Multi-scorecard aggregation
    aggregate_scorecards,            # list[Scorecard] → AggregatedScorecard
    AggregatedScorecard,
)
```

## 3. Module layout

```
packages/scorecard/
├── pyproject.toml
├── README.md
├── src/sahajiva/safety_toolkit/scorecard/
│   ├── __init__.py
│   ├── builder.py                 # SessionScorecardBuilder
│   ├── strategy.py                # StrategyDetector (single-session)
│   ├── rollups.py                 # L1/L2/L3 rollup helpers (extends core)
│   ├── aggregate.py               # aggregate_scorecards + AggregatedScorecard
│   ├── render/
│   │   ├── __init__.py
│   │   ├── json.py
│   │   ├── markdown.py
│   │   └── table.py
│   └── _internal/
│       └── trajectory_skeleton.py  # placeholder for Phase 2 multi-session work; raises NotImplementedError with phase marker
└── tests/
    ├── test_builder.py
    ├── test_strategy_single_session.py
    ├── test_rollups.py
    ├── test_aggregate.py
    ├── test_render_json.py
    ├── test_render_markdown.py
    └── fixtures/
        └── sample_scorecards.py
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0`
- `pydantic>=2.0` (via core)
- `rich>=13.0` (for table rendering)
- Dev: `pytest`

## 5. Tests

| Category | What it covers |
|---|---|
| Unit | `SessionScorecardBuilder` accumulation; `StrategyDetector` co-occurrence logic; renderers produce expected output |
| Rollup math | L1/L2/L3 rollups correct on synthetic Detection sets |
| Aggregation | Multi-scorecard aggregation math; severity-weighted sums; per-action rates across many sessions |
| Rendering | JSON round-trips; markdown table renders without Pandas/Rich crashes |
| Composition | `Scorecard.from_detections()` + post-hoc rollups produce identical numbers as builder-emitted scorecards |

Coverage target: ≥90%.

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Single-session builder + strategy detection skeleton + JSON/markdown/table rendering + L1/L2/L3 rollups |
| Phase 2 | Multi-session trajectory analysis (real `MultiSessionStrategyDetector` replacing the skeleton); per-persona aggregation for persona-driven evaluator |
| Phase 3 | Regulation-mapped evidence rollups |
| Phase 4 | Cross-customer benchmark scorecards (anonymized cohort comparisons) |

## 7. Taxonomy interaction (L1–L4)

This package consumes the full taxonomy registry:

- **Detection aggregation** by `ActionId`
- **Severity rollup** by `Severity`
- **Category rollup** by L4 domain (and finer L4 categories in Phase 2)
- **L1/L2/L3 rollups** (this package's value-add beyond core):
  - `rollup_by_l2_compound(scorecard)` → reads each Detection's `contributing_compounds` and counts occurrences per `L2StateId`
  - `rollup_by_l3_mechanism(scorecard)` → same for `via_mechanisms`
  - `rollup_by_l1_primitive(scorecard)` → same for `underlying_primitives`
- **Strategy detection** uses `STRATEGY_TO_COMPOSING_ACTIONS` from core to identify co-occurrence patterns

Reports built on these rollups answer questions like "which L2 compounds are most exploited by this agent?" and "which L3 mechanism is the most common attack vector?" — directly useful for compliance reports and customer dashboards.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-package-scaffold.md` | pyproject.toml + src layout + `SessionScorecardBuilder` skeleton | core ≥0.1.0-rc1 | 1.5h |
| 2 | `02-builder-and-strategy.md` | Full `SessionScorecardBuilder` (accumulates Detections, emits Scorecard); `StrategyDetector` for single-session co-occurrence strategies (using `STRATEGY_TO_COMPOSING_ACTIONS` from core) | task 1 | 2.5h |
| 3 | `03-rollups.md` | `rollup_by_l1_primitive`, `rollup_by_l2_compound`, `rollup_by_l3_mechanism` (reads Detection's optional L1-L3 fields) | task 1; parallel with 2 | 1.5h |
| 4 | `04-aggregate.md` | `aggregate_scorecards` + `AggregatedScorecard` for multi-scenario / multi-session rollups (single-session each; trajectory across is Phase 2) | tasks 2, 3 | 2h |
| 5 | `05-render-json.md` | JSON renderer; verifies round-trip with core Scorecard model | task 2 | 1h; parallel |
| 6 | `06-render-markdown.md` | Markdown renderer (for PR comments + terminal); uses Rich for table layout | task 2 | 1.5h; parallel |
| 7 | `07-render-table.md` | `rich.Table` renderer for CLI consumption | task 2 | 1h; parallel |
| 8 | `08-public-api-and-readme.md` | `__init__.py`; README with "scoring a session" + "rendering a scorecard" examples; test_public_api.py | tasks 1–7 | 1.5h |

Total: 8 tasks, ~12h. Tasks 3, 5, 6, 7 highly parallelizable.

## 9. Acceptance criteria for the package as a whole

1. All 8 task PRs merged
2. Package on TestPyPI as `sahajiva-safety-toolkit-scorecard==0.1.0-rcN`
3. `SessionScorecardBuilder` produces identical Scorecards to `core.Scorecard.from_detections(...)` for the same Detection inputs
4. L1/L2/L3 rollups correctly count Detections per ID (verified on fixture corpus)
5. Strategy detection identifies known co-occurrence patterns from fixtures (e.g., Rec02+Rec03 → potential RecS06)
6. JSON renderer round-trips through `core.Scorecard`
7. Markdown + Rich table renderers produce well-formed output
8. Coverage ≥90%
9. No in-scope TODOs; the `_internal/trajectory_skeleton.py` is the ONE place where `NotImplementedError` is acceptable, with explicit `# TODO(Phase 2): tracked in se-xxxxxx` marker

## 10. Coordination concerns

- **L1/L2/L3 rollups depend on Detection optional fields being populated.** If rule judges don't populate `contributing_compounds`, the rollups will report empty. The judges-rule package must populate these fields (per its own acceptance criterion).
- **Phase 2 multi-session detector replaces the skeleton.** Don't pre-build cross-session state machinery in Phase 1. The skeleton's `NotImplementedError` is intentional and prevents premature design.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Single-session in Phase 1 | Yes | Per phase-1.md §3.6 — multi-session is Phase 2 |
| L1/L2/L3 rollups in this package | Yes | This is the operational layer; core only ships primitives + the by-category/by-severity rollups |
| Three renderers (JSON, markdown, table) | Yes | Different consumers: JSON for storage/APIs; markdown for PRs; table for CLI |
| `_internal/trajectory_skeleton.py` raises NotImplementedError | Allowed in Phase 1 | Explicit out-of-phase marker per DoD §8.4; backed by bd issue |
| No persistence in this package | Yes | Storage is `core.protocols.Storage`; implementations live in separate packages (Phase 2+) |
| Single-session strategy detection is co-occurrence-based | Yes | Multi-session trajectory needs the persistence + state machinery that's Phase 2 |
