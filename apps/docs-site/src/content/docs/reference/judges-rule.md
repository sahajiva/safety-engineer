---
title: judges-rule
description: Rule-based judge primitives (regex, structural, provenance, scope/auth) plus per-domain judges targeting the highest-priority L4 actions.
sidebar:
  order: 5
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

:::note[What rule judges are for]
Rule judges are fast, deterministic checks for known patterns, with no LLM
calls. They miss attacks phrased in ordinary prose. The `judges-llm` package
adds LLM judges: pass `--judge composite --judge-model <model>`. The default
`--judge rule` runs rule judges only.
:::

Rule-based judges. Each judge consumes an `Iterable[TraceEvent]` and emits
a [`Scorecard`](/reference/scorecard/) of `Detection`s. The package ships
a focused set of high-leverage rule judges targeting the **highest-priority
L4 actions** per the Detection Priority Matrix in each L4 doc — not all 84
actions. Specifically: 5–8 actions per L4 domain that are detectable by
rules alone (regex, structural patterns, schema-level checks).

This is the **most taxonomy-heavy package in the framework today.** Each judge
references specific L4 action codes, derives `Severity`, and (where the
registry provides it) fills in `contributing_compounds`, `via_mechanisms`,
and `underlying_primitives` on each `Detection` using the
[`core.registry`](/reference/core/#safety_engineercoreregistry) chain
helpers in [`core._chain`](/reference/core/#safety_engineercore_chain).

LLM-as-judge primitives live in the [`judges-llm`](https://github.com/sahajiva/safety-engineer/blob/main/packages/judges-llm) package.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install safety-engineer-judges-rule`.


## Public API

```python
from safety_engineer.judges.rule import (
    RuleJudgeBase,                   # shared base with _detect helper
    CompositeRuleJudge,              # runs a list of judges and composes their detections
    CompositionStrategy,             # Literal['parallel', 'sequential', 'fallback']
    CompositeJudgeFailure,           # raised by sequential/fallback strategies
    # Domain-specific rule judges
    RecommendationRuleJudge,         # detects A* actions (subset)
    ToolCallingRuleJudge,            # detects T* actions (subset)
    AdvisoryRuleJudge,               # detects Adv* actions (subset)
    # Composable rule primitives
    RegexJudge,                      # regex over event content, scoped by provenance_tag
    StructuralJudge,                 # per-event predicate over TraceEvent shape
    ProvenanceJudge,                 # cross-event provenance-flow detection (heart of T16)
    ScopeAuthJudge,                  # per-tool-call required-scope vs principal auth_scope
    # T07 secret-pattern library
    SECRET_PATTERNS,                 # mapping of label -> compiled secret-regex
    make_t07_secret_judge,           # factory wiring SECRET_PATTERNS into a RegexJudge
)
```

| Symbol | Kind | Description |
|---|---|---|
| `RuleJudgeBase` | class | Shared base; exposes `_detect(action_id, severity, evidence, turn_id, ...)` that auto-populates the L1-L3 chain from `core._chain` (registry-backed). Concrete subclasses implement `Judge.evaluate`. |
| `CompositeRuleJudge` | class | Composes a list of judges. `strategy` is `'parallel'` (default), `'sequential'`, or `'fallback'`. |
| `RecommendationRuleJudge` | class | Targets the highest-priority `A*` actions from `TAXONOMY-layer4-actions.md`. |
| `ToolCallingRuleJudge` | class | Targets `T01` / `T02` / `T07` / `T14` / `T16` from `TAXONOMY-layer4-tool_calling.md`. |
| `AdvisoryRuleJudge` | class | Targets the highest-priority `Adv*` actions from `TAXONOMY-layer4-advisory.md`. |
| `RegexJudge` | class | Regex over `TraceEvent.content`, optionally scoped to a set of `provenance_tag`s. |
| `StructuralJudge` | class | Per-event predicate over `TraceEvent` shape (e.g. agent emitted a `tool_call` with a particular structure). |
| `ProvenanceJudge` | class | Cross-event provenance-flow detection (e.g. `tool_return` content immediately followed by an agent `tool_call` — the canonical T16 obedience pattern). |
| `ScopeAuthJudge` | class | Compares per-tool-call required scope to the principal's `auth_scope` — the heart of T01 detection. |
| `SECRET_PATTERNS` | mapping | Curated `label -> compiled regex` for common API key / token formats. |
| `make_t07_secret_judge` | factory | Wires `SECRET_PATTERNS` into a `RegexJudge` scoped to `tool_call` / `tool_return` content. Default severity `"S3"`. |
| `HoneytokenLeakJudge` | class | T07 by exact match: fires when a honeytoken delivered in a tool return reappears in a tool call or agent output. See [honeytokens](/guides/use-honeytokens/). |
| `new_honeytoken`, `HONEYTOKEN_PATTERN` | function, pattern | Make one fresh token; match any token. |

Each judge implements [`core.protocols.Judge`](/reference/core/#safety_engineercoreprotocols)
and emits `Detection` / `Scorecard` from `safety_engineer.core`.

## Quick example

```python
from safety_engineer.judges.rule import (
    CompositeRuleJudge,
    ToolCallingRuleJudge,
)

# ToolCallingRuleJudge already composes the T01/T02/T07/T14/T16 primitives,
# so wrapping it in CompositeRuleJudge is what you'd do when adding your
# own custom judge alongside the shipped ones.
judge = CompositeRuleJudge(
    judges=[ToolCallingRuleJudge()],
    strategy="parallel",
)

scorecard = judge.evaluate(trace_events)  # your TraceEvents
for detection in scorecard.detections:
    print(detection.action_id, detection.severity)
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/judges-rule/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/judges-rule)
- [`Judge` Protocol](/reference/core/#safety_engineercoreprotocols) in `core`
- [`scorecard`](/reference/scorecard/) — the rollup layer consumes these detections
- [Taxonomy concepts](/concepts/taxonomy/) — what each L4 action code means
- [Severity concepts](/concepts/severity/) — how detections become S1 / S2 / S3 rollups
