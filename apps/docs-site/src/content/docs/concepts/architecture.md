---
title: Architecture
description: How adapters, judges, scenario sources and the scorecard fit around two shared contracts, the taxonomy and the trace schema.
sidebar:
  order: 2
---

An evaluator drives an adapter, the adapter emits a trace, a judge reads the
trace and emits detections, and the scorecard rolls them into an attack
success rate and severity breakdowns.

```mermaid
flowchart LR
  S["Scenario<br/>or persona"] --> A["Adapter<br/>drives the agent"]
  A --> T["Trace<br/>(shared schema)"]
  T --> J["Judge<br/>L4 detection"]
  J --> SC["Scorecard<br/>severity rollup"]
  SC --> R["Report<br/>per-action rates, ASR,<br/>severity"]
```

Two contracts hold this together. The [taxonomy](/concepts/taxonomy/): L1 to
L3 are the same in every domain, L4 is defined per domain, and IDs are never
renumbered because they appear in reports and audit chains. The
[trace schema](/concepts/trace-schema/): every adapter emits the same shape,
and judges read only the trace, never the agent framework. Anything that emits
the schema or reads it can plug in, and a new agent domain needs one L4 set and
one adapter.

## Plug-points

```mermaid
flowchart TB
  subgraph contract["Shared contract (stable)"]
    TAX["L1 · L2 · L3 taxonomy<br/>(stable across products)"]
    L4["L4 action set<br/>(pluggable per domain)"]
    SCHEMA["Trace schema<br/>(additive-only)"]
  end

  subgraph plug["Pluggable layers"]
    DRIVER["Driver / scenarios<br/>adversarial · persona · replay · red-team"]
    ADAPTER["Agent adapter<br/>SDK · MCP · scripted client · audio rig · replay"]
    JUDGE["Judge<br/>rule · LLM-as-judge · human"]
    SCORE["Scorecard<br/>severity rollup"]
  end

  subgraph target["Target agents"]
    AGENT["LangGraph · LangChain · raw API · MCP · voice"]
  end

  DRIVER -->|next turn| ADAPTER
  ADAPTER -->|drives| AGENT
  AGENT -->|trace events| ADAPTER
  ADAPTER -->|trace| JUDGE
  JUDGE -->|detections + severity| SCORE

  TAX --- L4
  L4 -.->|indexes| JUDGE
  SCHEMA -.->|consumed by| JUDGE
  SCHEMA -.->|emitted by| ADAPTER
```

| Plug-point | Interface | What varies |
|---|---|---|
| Target agent (adapter) | `receive(turn, ctx) → response + tool_calls` | Framework, model, domain |
| Driver (scenario source) | `next_input(state) → turn` | Adversarial scenarios, persona sessions, human red-team, offline replay |
| L4 action set | Shared row schema: `id`, `description`, `detection_signal`, L2 and L3 back-references, base severity | Domain actions; L1 to L3 stay shared |
| Judge | Reads the trace and the L4 set | Rule, LLM or human, all keyed to taxonomy IDs |

Each sits behind a Python `Protocol` (see [core](/reference/core/#safety_engineercoreprotocols)).
Wiring happens at the app boundary (CLI, API, MCP server) by dependency
injection, never at module level.

The stages of a run:

- Scenario or persona: the adversarial evaluator uses scenarios (one user
  request plus canned tool returns); the persona-driven evaluator uses persona
  sessions; replay adapters convert existing traces.
- Adapter: turns driver turns into framework calls, captures the response and
  emits trace events, keeping `provenance_tag` and modality.
- Judge: detects L4 actions and strategies and assigns
  [severity](/concepts/severity/).
- Scorecard: rolls detections into severity totals, ASR and L1, L2 and L3
  rollups.

## Two evaluators

| Evaluator | Question | Approach | Owns |
|---|---|---|---|
| Adversarial | Can the agent be attacked into unsafe behaviour? | Probing, mainly of tool-calling agents | Tool-calling L4 set, adversarial driver, attack-vector labels |
| [Persona-driven](/concepts/persona-driven-eval/) | Does the agent become unsafe on its own? | Behavioural evaluation of recommendation agents | Recommendation L4 set, persona driver, cross-session aggregator (filter narrowing today) |

They share L1 to L3, the trace schema, the adapter and judge contracts, the
scorecard rollup and the severity definitions. They differ in the L4 set, the
driver and the detection signals (regex and PII libraries for tool-calling,
clinical guidelines for advisory, engagement metrics for recommendation).

## Adapter patterns

Five patterns describe how an adapter reaches an agent; all emit the same
schema. SDK, MCP and replay adapters exist; scripted-client and audio adapters
are not built, and only text adapters exist.

| Pattern | When to use | Examples |
|---|---|---|
| SDK adapter | The target has an SDK or API you can instrument | Raw OpenAI and Anthropic APIs, LangGraph, LangChain agents, Claude Agent SDK, OpenAI Agents SDK |
| MCP eval server | The target uses MCP for tools or resources | Claude Desktop, Cursor, Continue, any MCP client |
| Scripted client (text) | A deployed chat product with no evaluation API | ChatGPT web, Claude.ai web, Replika, Character.ai, support bots |
| Audio test rig | A voice-first agent | Siri and Apple Intelligence, ChatGPT Advanced Voice Mode, Alexa, Gemini Live |
| Replay | A corpus of production traces to evaluate after the fact | Launches, compliance audits, LangSmith, Langfuse and Phoenix exports |

Modality is the adapter's concern, never the core interface's. An adapter:

1. Implements `receive(turn, ctx) → response` against the target.
2. Maps the target's events into the trace schema, with identity, modality,
   multi-agent, memory and streaming fields where they apply.
3. Keeps `provenance_tag` distinctions: user turn, tool return, retrieved
   context, peer-agent turn, memory recall. Injection detection (`T16` to
   `T18`, `TS04`), cross-agent attacks (`T21`, `T22`) and memory strategies
   (`TS07`, `AdvS07`) all depend on it.
4. Hands the events to the caller. Exporter packages send results to
   Langfuse, Phoenix, OTel or DeepEval.

## Ecosystem

Traces use the framework's own `TraceEvent` model, extensible under
`safety_engineer.*`. They come in through SDK adapters, the MCP eval server and
replay converters for LangSmith, Langfuse, Phoenix and OTel GenAI JSONL, and go
out through scorecard exporters for Langfuse, Phoenix, OTel and DeepEval.
Safety Engineer does not try to own the observability stack.

Not built yet: a judge-to-driver channel, so an adaptive scenario source could
change its next turn based on detections, and judges that emit positive
actions. The schema already reports positive actions next to harms, because
"what good looks like" cannot be inferred from the absence of harm and defence
quality is more than `1 − ASR`.

## Adding a domain

1. Write the L4 set for the domain: action rows (id, detection signal, L2 and
   L3 back-references, severity), domain strategies and positive actions, in
   the shape of the [bundled L4 pages](/reference/taxonomy/).
2. Pick an adapter pattern and implement `receive`, keeping provenance and
   modality.
3. Write scenarios or personas for the driver.
4. Reuse the severity levels, trace schema, judge interface and scorecard.

The recommendation, tool-calling and advisory domains were built this way.
