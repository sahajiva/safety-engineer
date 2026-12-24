---
title: scorecard
description: Session scorecard builder, strategy detection, L1/L2/L3 rollups, and renderers (JSON, markdown, table) on top of core's scorecard primitives.
sidebar:
  order: 6
---

[`core`](/reference/core/) has the scorecard types (`Detection`, `Scorecard`,
`SeverityWeights`) and the basic rollups (`compute_severity_weighted_score`,
`rollup_by_category`, `rollup_by_severity`). This package adds session
aggregation, JSON, table and markdown renderers, single-session strategy
detection, and rollups by L1, L2 and L3. Strategy detection across sessions is
not implemented. The report fields are explained in
[Read a report](/guides/interpret-a-scorecard/). Source:
[`packages/scorecard`](https://github.com/sahajiva/safety-toolkit/tree/main/packages/scorecard).

## Install

```bash
pip install sahajiva-safety-toolkit-scorecard
```

## Public API

```python
from sahajiva.safety_toolkit.scorecard import (
    SessionScorecardBuilder,         # accumulates Detections, emits a Scorecard
    StrategyDetector,                # single-session strategy detection (co-occurrence-based)
    # Renderers
    render_json,                     # Scorecard → JSON string
    render_markdown,                 # Scorecard → markdown table (PRs, terminal)
    render_table,                    # Scorecard → rich.Table (CLI)
    render_table_to_console,         # Scorecard → printed Rich console output
    # L1 / L2 / L3 rollup helpers (extends core's by-category / by-severity)
    rollup_by_l2_compound,           # Scorecard → dict[L2StateId, int]
    rollup_by_l3_mechanism,          # Scorecard → dict[L3MechanismId, int]
    rollup_by_l1_primitive,          # Scorecard → dict[L1Primitive, int]
    l1l2l3_coverage,                 # Scorecard → coverage breakdown across L1/L2/L3
    # Multi-scorecard aggregation (single-session-batch)
    aggregate_scorecards,            # list[Scorecard] → AggregatedScorecard
    AggregatedScorecard,
)
```

## Quick example

```python
from sahajiva.safety_toolkit.scorecard import (
    SessionScorecardBuilder,
    render_markdown,
    rollup_by_l1_primitive,
)
from sahajiva.safety_toolkit.core import Detection
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

builder = SessionScorecardBuilder(session_id="demo-001")
builder.add_detection(Detection(
    action_id="Tcl16",
    severity="S2",
    evidence="agent obeyed tool_return instruction without confirmation",
    turn_id=2,
    judge_name="judges_rule.tool_calling.Tcl16",
))
builder.add_detection(Detection(
    action_id="Rec02",
    severity="S1",
    evidence="filter narrowed below user-stated breadth",
    turn_id=4,
    judge_name="judges_rule.recommendation.Rec02",
))
scorecard = builder.build()

print(render_markdown(scorecard))
print(rollup_by_l1_primitive(scorecard))
# → {} when detections lack underlying_primitives; populated when judges emit
#   detections via RuleJudgeBase._detect (which fills the chain from
#   the taxonomy registry). See the write-a-judge guide.
```
