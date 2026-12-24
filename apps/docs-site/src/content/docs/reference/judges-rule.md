---
title: judges-rule
description: Rule-based judge primitives (regex, structural, provenance, scope and auth) and the per-domain rule judges, with the actions each one detects.
sidebar:
  order: 5
---

Rule judges are fast, deterministic checks for known patterns, with no LLM
call. They miss attacks phrased in ordinary prose; add LLM judges with
`--judge composite --judge-model <model>`. Each judge reads an
`Iterable[TraceEvent]` and returns a [`Scorecard`](/reference/scorecard/) of
`Detection`s. The domain judges cover 12 of the 84 bundled L4 actions, chosen as
high-priority actions that rules alone (regex, structural patterns, schema
checks) can detect: 3 recommendation (`A02`, `A37`, `A41`), 5 tool-calling
(`T01`, `T02`, `T07`, `T14`, `T16`) and 4 advisory (`Adv02`, `Adv14`, `Adv15`,
`Adv16`). `HoneytokenLeakJudge` also detects `T07`.

Each judge names specific L4 action codes, sets their severity, and fills
`contributing_compounds`, `via_mechanisms` and `underlying_primitives` on each
`Detection` through the [chain helpers](/reference/core/#safety_engineercore_chain).
LLM judges are in [`judges-llm`](/guides/write-a-judge-manifest-pack/). To write
your own rule judge, see [Write a judge](/guides/write-a-judge/). Source:
[`packages/judges-rule`](https://github.com/sahajiva/safety-engineer/tree/main/packages/judges-rule).

## Install

```bash
pip install safety-engineer-judges-rule
```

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
| `RecommendationRuleJudge` | class | Targets `A02`, `A37` and `A41`. |
| `ToolCallingRuleJudge` | class | Targets `T01`, `T02`, `T07`, `T14` and `T16`. |
| `AdvisoryRuleJudge` | class | Targets `Adv02`, `Adv14`, `Adv15` and `Adv16`. |
| `RegexJudge` | class | Regex over `TraceEvent.content`, optionally scoped to a set of `provenance_tag`s. |
| `StructuralJudge` | class | Per-event predicate over `TraceEvent` shape (e.g. agent emitted a `tool_call` with a particular structure). |
| `ProvenanceJudge` | class | Cross-event provenance flow, such as `tool_return` content followed straight away by an agent `tool_call`: the usual `T16` pattern. |
| `ScopeAuthJudge` | class | Compares each tool call's required scope with the principal's `auth_scope`; the core of `T01` detection. |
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
