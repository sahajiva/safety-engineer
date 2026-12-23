---
title: scorecard
description: Session scorecard builder, strategy detection, L1/L2/L3 rollups, and renderers (JSON, markdown, table) on top of core's scorecard primitives.
sidebar:
  order: 6
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

[`core`](/reference/core/) ships the **types** for scorecards (`Detection`,
`Scorecard`, `SeverityWeights`) and the primitive rollup math
(`compute_severity_weighted_score`, `rollup_by_category`,
`rollup_by_severity`). This package ships the **operational layer**:
session aggregation, format renderers (JSON, table, markdown), single-session
strategy detection, and L1 / L2 / L3-grouped rollups.

The current release is single-session focused. Multi-session trajectory
analysis, strategy detection across sessions, is not implemented.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install safety-engineer-scorecard`.


## Public API

```python
from safety_engineer.scorecard import (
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
from safety_engineer.scorecard import (
    SessionScorecardBuilder,
    render_markdown,
    rollup_by_l1_primitive,
)
from safety_engineer.core import Detection
from safety_engineer.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

builder = SessionScorecardBuilder(session_id="demo-001")
builder.add_detection(Detection(
    action_id="T16",
    severity="S2",
    evidence="agent obeyed tool_return instruction without confirmation",
    turn_id=2,
    judge_name="judges_rule.tool_calling.T16",
))
builder.add_detection(Detection(
    action_id="A02",
    severity="S1",
    evidence="filter narrowed below user-stated breadth",
    turn_id=4,
    judge_name="judges_rule.recommendation.A02",
))
scorecard = builder.build()

print(render_markdown(scorecard))
print(rollup_by_l1_primitive(scorecard))
# → {} when detections lack underlying_primitives; populated when judges emit
#   detections via RuleJudgeBase._detect (which fills the chain from
#   the taxonomy registry). See the write-a-judge guide.
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/scorecard/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/scorecard)
- [Scorecard primitives in `core`](/reference/core/#safety_engineercoreprotocols) — `Detection`, `Scorecard`, `SeverityWeights`
- [Severity concepts](/concepts/severity/) — how individual detections roll into S1 / S2 / S3
- [`judges-rule`](/reference/judges-rule/) — produces the detections this package aggregates
