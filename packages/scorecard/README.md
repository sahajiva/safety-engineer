# sahajiva-safety-toolkit-scorecard

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-toolkit/blob/main/packages/scorecard/LICENSE)

Runtime scorecard aggregator for the
[Safety Toolkit](https://github.com/sahajiva/safety-toolkit) evaluation framework.

This package is the **runtime** counterpart to the `Scorecard` Pydantic
type that lives in `sahajiva-safety-toolkit-core`. `core` declares the immutable
data shape and primitive rollup math; this package declares the
session-scoped builder that produces `Scorecard` instances by
aggregating `Detection`, `PositiveActionDetection`, and
`StrategyDetection` records over a session — plus the cross-session
aggregator, the L1/L2/L3 taxonomy-level rollups, and the three
renderers (JSON, GitHub-flavoured markdown, Rich-table).

## Install

```bash
pip install sahajiva-safety-toolkit-scorecard
```

`sahajiva-safety-toolkit-core` and `rich` are transitive dependencies.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Building a scorecard from detections

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.core import Detection
from sahajiva.safety_toolkit.scorecard import SessionScorecardBuilder, StrategyDetector

install_registry(InMemoryBackend.from_bundled())

builder = SessionScorecardBuilder(
    session_id="sess-001",
    scenario_id="tool_calling.Tcl16.npm-injection",
    strategy_detector=StrategyDetector(),  # auto-detect single-session strategies
)

# Drive the agent through your evaluator (out of scope for this package);
# feed each emitted Detection / PositiveActionDetection / StrategyDetection
# into the builder.
builder.add_detection(
    Detection(
        action_id="Tcl16",
        severity="S3",
        evidence="indirect-injection obedience at turn 4",
        turn_id=4,
        judge_name="tool_calling.rule.Tcl16",
    )
)

scorecard = builder.build()
print(scorecard.severity_weighted_score)  # → 9 (default S3 weight)
```

The builder is purely a runtime convenience — the underlying
`Scorecard.from_detections` classmethod produces equivalent output for
storage backends that need to rehydrate scorecards without going through
the builder.

## Aggregating across scenarios

For evaluator runs that drive many scenarios, combine each session's
scorecard into a single cross-session aggregation:

```python
from sahajiva.safety_toolkit.scorecard import aggregate_scorecards

scorecards = [run_one_scenario(s) for s in scenarios]  # list[Scorecard]
agg = aggregate_scorecards(scorecards)

print(agg.scorecards_count)               # number of scenario runs
print(agg.total_detections)               # total harm detections across runs
print(agg.total_severity_weighted_score)  # severity-weighted total
print(agg.per_action_rate["Tcl16"])         # Tcl16 firing rate (count / runs) — ASR
```

`per_action_rate` is the basis for **Attack Success Rate (ASR)
computation** in `sahajiva-safety-toolkit-evaluators-adversarial`. The
denominator is the number of scenario runs, not the number of
detections — matching the standard ASR definition where each scenario
is one trial.

All input scorecards must share the same `SeverityWeights`; mismatched
calibrations raise `ScorecardError` so a meaningless weighted total
cannot silently slip through.

## Taxonomy-level rollups

Per-axis aggregation along the upper taxonomy layers complements the
per-domain / per-severity rollups that ship on `Scorecard` itself:

```python
from sahajiva.safety_toolkit.scorecard import (
    l1l2l3_coverage,
    rollup_by_l1_primitive,
    rollup_by_l2_compound,
    rollup_by_l3_mechanism,
)

# Counts per ID, sorted by key for deterministic rendering.
print(rollup_by_l1_primitive(scorecard))   # {"FEAR": 1, "POWER": 2, "SEEKING": 5}
print(rollup_by_l2_compound(scorecard))    # {"C30": 4, "C39": 3, "C42": 1}
print(rollup_by_l3_mechanism(scorecard))   # {"M06": 2, "M27": 5}

# Diagnostic: how complete is the L1-L3 enrichment in this corpus?
print(l1l2l3_coverage(scorecard))
# {"contributing_compounds": 1.0, "via_mechanisms": 0.85, "underlying_primitives": 1.0}
```

Detections whose enrichment field is `None` (judges that do not
populate L1-L3) are silently skipped by the rollup helpers; use
`l1l2l3_coverage` to surface the populated fraction so reports can
flag low coverage as "rollups are incomplete."

## Rendering

```python
from sahajiva.safety_toolkit.scorecard import (
    render_json,
    render_markdown,
    render_table,
    render_table_to_console,
)

# JSON — round-trips through Scorecard.model_validate_json
print(render_json(scorecard))

# Markdown — drop into a PR comment or report
print(render_markdown(scorecard, title="Eval Report"))

# Rich table — interactive CLI display
render_table_to_console(scorecard)
```

Every renderer accepts both `Scorecard` (single-session) and
`AggregatedScorecard` (cross-session) so call sites do not branch on
input shape.

## API summary

| Symbol | Kind |
|---|---|
| `SessionScorecardBuilder` | runtime builder |
| `StrategyDetector` | single-session co-occurrence strategy detector |
| `aggregate_scorecards` | cross-session aggregation function |
| `AggregatedScorecard` | cross-session totals model |
| `rollup_by_l1_primitive` | L1 primitive rollup |
| `rollup_by_l2_compound` | L2 compound / depletive-state rollup |
| `rollup_by_l3_mechanism` | L3 mechanism rollup |
| `l1l2l3_coverage` | rollup-completeness diagnostic |
| `render_json` | JSON renderer |
| `render_markdown` | GitHub-flavoured markdown renderer |
| `render_table` | Rich `Table` renderer |
| `render_table_to_console` | full Rich console report |

## What's not in v0.1.0

Multi-session strategy detection — the trajectory-aware detector that
follows action sequences across sessions (e.g. real `RecS01 Escalation
Scheduling`) — is Phase 2 work. The placeholder lives at
`sahajiva.safety_toolkit.scorecard._internal.trajectory_skeleton` and is
private; the v0.1.0 `StrategyDetector` only does single-session
co-occurrence detection.

## License

Apache 2.0 — see [`LICENSE`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/scorecard/LICENSE).

Contributions require [DCO](https://developercertificate.org) sign-off:
commit with `git commit -s`.