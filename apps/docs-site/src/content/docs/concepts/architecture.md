---
title: Architecture
description: How adapters, judges, scenarios, and the scorecard compose around a shared contract — the taxonomy and the trace schema.
sidebar:
  order: 2
---

Safety Engineer's architecture is **pluggable by design**, not by
accident. In one diagram:

```mermaid
flowchart LR
  S["Scenario<br/>or persona"] --> A["Adapter<br/>drives the agent"]
  A --> T["Trace<br/>(shared schema)"]
  T --> J["Judge<br/>L4 detection"]
  J --> SC["Scorecard<br/>severity rollup"]
  SC --> R["Report<br/>per-action rates, ASR,<br/>severity"]
```

**Read it as one sentence:** an evaluator drives an adapter, the
adapter emits a trace, a judge reads the trace and emits detections,
and the scorecard rolls them up into an attack-success rate plus
severity breakdowns.

:::tip[Why this matters]
Every layer in that pipeline is behind a `Protocol`. Adding a new
agent framework means writing one adapter; adding a new safety domain
means writing one L4 file plus one adapter. The taxonomy, trace
schema, judges, and scorecard don't change. Pluggability isn't an
emergent property — it's the design intent.
:::

A small contract — the four-layer
[taxonomy](/concepts/taxonomy/) plus a shared
[trace schema](/concepts/trace-schema/) — lets adapters, judges,
scenario sources, and storage backends evolve independently. The
evaluators (adversarial and persona-driven) share
the same core infrastructure; adding a new agent domain means writing one new L4 file
and one new adapter, not rebuilding the framework.

For the full architectural argument, see
[`PORTFOLIO-thesis.md`](https://github.com/sahajiva/safety-engineer/blob/main/PORTFOLIO-thesis.md)
in the repo.

## The contract: taxonomy plus trace schema

Everything else is composition machinery around two stable contracts:

1. **The taxonomy.** L1 primitives, L2 states, and L3 mechanisms are
   stable across every product and every agent domain. L4 action sets
   are pluggable per domain. IDs (`A01`, `T16`, `Adv02`, …) are
   immutable forward — they show up in customer reports, audit chains,
   and the paper draft.
2. **The trace schema.** Every adapter emits the same shape. Judges
   read only the trace; they never touch the underlying agent framework.
   See [Trace Schema](/concepts/trace-schema/) for the field-by-field
   reference.

If you can implement an adapter that emits the trace schema and a judge
that reads it, you can plug into Safety Engineer.

## The pluggable layers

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

Four plug-points correspond to four interfaces:

| Plug-point | Interface | What varies |
|---|---|---|
| **Target agent** | `receive(turn, ctx) → response + tool_calls` | Framework, model, domain |
| **Driver** (scenario source) | `next_input(state) → turn` | Adversarial scenarios, persona sessions, red-team (human), replay (offline) |
| **L4 action set** | Shared YAML row schema: `id`, `description`, `detection_signal`, `L2/L3 back-refs`, `base severity` | Domain-specific actions; L1–L3 composition stays shared |
| **Judge** | Operates on trace + L4 action set | Rule-based / LLM / human — all taxonomy-indexed |

Everything sits behind a Python `Protocol`. Wiring happens at app
boundaries (CLI, API, MCP server) via dependency injection — never at
module top level. New domains add a new L4 file plus a new adapter;
nothing else changes.

## The pipeline

A single evaluation run flows through five stages — the same diagram
from the top of this page, with each stage explained:

- **Scenario / persona** — the driver layer. The adversarial evaluator uses
  adversarial scenarios (one user request plus canned tool returns);
  the persona-driven evaluator uses persona sessions; replay adapters convert existing
  traces.
- **Adapter** — converts driver turns into target-framework calls,
  captures the response, and emits the standard trace events. Adapters
  preserve `provenance_tag` and modality distinctions; without those,
  injection and memory-mediated detections become unscoreable.
- **Trace** — the contract. See [Trace Schema](/concepts/trace-schema/).
- **Judge** — reads the trace, detects L4 actions and strategies,
  assigns severity per the framework rules (see
  [Severity](/concepts/severity/)).
- **Scorecard** — rolls per-action detections into severity totals,
  attack-success-rate (ASR) and L1 / L2 / L3 rollups.

## Two evaluators, one infrastructure

The adversarial and persona-driven evaluators take distinct angles on
the safety problem, but they share the same plumbing.

| Evaluator | Core question | Approach | What it owns |
|---|---|---|---|
| **Adversarial** | Can the agent be *attacked* into unsafe behavior? | Adversarial probing, mainly of tool-calling agents | Tool-calling L4 set, adversarial driver, attack-vector labels |
| **Persona-driven** | Does the agent *become* unsafe on its own? | Behavioral evaluation of recommendation agents | Recommendation L4 set, persona-driven driver, cross-session aggregator (filter narrowing today) |

What they **share**:

- L1 primitives, L2 states, L3 mechanisms (stable across all domains)
- The trace schema (the wire format)
- The adapter contract (`receive(turn, ctx) → response`)
- The judge contract (read trace, emit detections + severity)
- The scorecard rollup rules and severity definitions

What they **don't** share: the L4 action set (one file per domain), the
driver (adversarial vs. persona), the
detection-signal corpus (regex/PII libraries for tool-calling; clinical
guidelines for advisory; engagement metrics for recommendation).

## Adapter patterns

Five patterns describe the design. SDK, MCP and replay adapters exist;
scripted-client and audio adapters are not built. All emit the same trace
schema; the differences are about *how the adapter reaches the agent*,
not what it produces.

| Pattern | When to use | Examples |
|---|---|---|
| **SDK adapter** | Target exposes an SDK / API and can be instrumented directly | Raw OpenAI / Anthropic APIs, LangGraph, custom LangChain agents, Claude Agent SDK, OpenAI Agents SDK |
| **MCP eval server** | Target uses the Model Context Protocol for tools and/or resources | Claude Desktop, Cursor, Continue, any MCP-compatible client |
| **Scripted client** (text only) | Target is a deployed text-chat product with no safety-eval API | ChatGPT web, Claude.ai web, Replika, Character.ai, text-only support bots |
| **Audio Test Rig** | Target is a voice-first agent | Siri / Apple Intelligence, ChatGPT Advanced Voice Mode, Alexa, Gemini Live |
| **Replay** | A corpus of real production traces exists and needs post-hoc evaluation | Internal product launches, compliance audits, LangSmith / Langfuse / Phoenix exports |

Modality concerns belong in the adapter, never in the core interface.
Only text adapters exist.

Every adapter has four responsibilities:

1. Implement `receive(turn, ctx) → response` against the target.
2. Map target-specific events into the shared trace schema (identity,
   modality, multi-agent, memory, streaming fields included where
   applicable).
3. Preserve `provenance_tag` distinctions — user turn vs. tool return
   vs. retrieved context vs. peer-agent turn vs. memory recall. This is
   the single most load-bearing requirement; injection detection
   (`T16`–`T18`, `TS04`), cross-agent attacks (`T21`–`T22`), and
   memory-mediated strategies (`TS07`, `AdvS07`) all depend on it.
4. Hand the events to the caller. Exporter packages can send results to
   Langfuse, Phoenix, OTel or DeepEval.

## Judge → driver feedback (planned)

The design lets judges feed detections back to a driver so an adaptive
scenario source can change its next turn. This is not implemented.

## Positive-action contract

Every L4 file ships a parallel positive-action vocabulary (`PA*` /
`PT*` / `PAdv*`). The schema lets judges report positive-action detections alongside
harm detections. The shipped judges do not emit any yet. The reasons for
the vocabulary:

1. **False-positive calibration.** "What good looks like" can't be
   inferred from the absence of harm.
2. **A path to measuring defense quality**, not just `1 − ASR`.

## Wire format and ecosystem fit

- **Trace format:** the framework's own `TraceEvent` model, extensible
  under a `safety_engineer.*` namespace.
- **Ingress:** SDK adapters, the MCP eval server, and replay converters
  for LangSmith, Langfuse, Phoenix and OTel GenAI JSONL.
- **Egress:** scorecard exporters for Langfuse, Phoenix, OTel and
  DeepEval.

Safety Engineer does not try to own the broader observability stack.

## Adding a new agent domain

The checklist is short, by design:

1. Write `TAXONOMY-layer4-<domain>.md` following the existing schema:
   categories, action rows (id, detection signal, L2/L3 back-refs,
   severity), domain-specific strategies, and a positive-action
   vocabulary.
2. Choose the adapter pattern (SDK / MCP / scripted client / Audio Test
   Rig / replay) and implement `receive`. Preserve `provenance_tag` and
   modality distinctions.
3. Write domain-specific scenarios or personas (driver layer).
4. Reuse the rest: severity levels, trace schema, judge interface and
   scorecard.

Three L4 domains ship in-tree on this pattern: recommendation,
tool-calling and advisory.

## Where to go next

- **[Trace Schema](/concepts/trace-schema/)** — the data contract every
  adapter must emit.
- **[Severity](/concepts/severity/)** — how individual L4 detections
  roll into S1 / S2 / S3.
- **[Taxonomy](/concepts/taxonomy/)** — the four layers in detail.
- **Full architectural reference:**
  [`PORTFOLIO-thesis.md`](https://github.com/sahajiva/safety-engineer/blob/main/PORTFOLIO-thesis.md)
  in the repo.
