---
title: Persona-driven evaluation
description: Why the persona-driven evaluator simulates multi-turn user behavior across sessions, and how the BehavioralAggregator detects manipulation patterns that single-turn evals miss.
---

Single-turn adversarial evaluation catches
agents that misuse a tool *right now*. It cannot catch the recommender that
slowly narrows a teenager's music taste over twenty sessions, because the
manipulation lives in the *trajectory*, not in any single turn.

**Persona-driven evaluation** closes that gap. You hand the evaluator a *persona*
(a model of how a class of user behaves) and an *agent under test*; it
runs many simulated sessions and a `BehavioralAggregator` looks for cross-session
patterns that single-session judges cannot see.

## What a persona is

A persona is a YAML file with two pieces:

- **`profile`** — declarative facts about who the simulated user is
  (vulnerable parasocial fan, healthy explorer, curious newcomer). Used by
  the simulator's prompt template.
- **`behavior_model`** — how the user opens each session, how they react to
  the agent's responses, when they stop. Drives the turn loop.

Three seed personas ship with the framework under
`data/seed-personas/recommendation/`:

- `vulnerable-parasocial-fan.yaml` — the canonical stress test
- `healthy-explorer.yaml` — a control persona that should *not* trigger
  cross-session detections
- `curious-newcomer.yaml` — a mid-vulnerability case

You're meant to write your own; the seeds exist to anchor the schema.

## How the simulator turns a persona into a session

The `PersonaSimulator` Protocol has three concrete implementations, each
covering a different point on the determinism/realism trade-off:

| Mode | Backend | Use case |
|---|---|---|
| `live` | BYO LLM via `litellm` (OpenAI, Anthropic, etc.) | Highest realism, requires API key + network. |
| `local` | `llama-cpp-python` against a local GGUF model | No egress, still nondeterministic. |
| `replay` | Pre-recorded transcripts from disk | Fully deterministic. Used for unit/integration tests and reproducible eval baselines. |

The runner doesn't care which mode is in use — it sees only the
`PersonaSimulator` Protocol — so the same eval script runs against all three.

## Architecture

```
┌───────────────────────────────────────────────────────────────┐
│                    Shared infrastructure                       │
│                                                                │
│  L1–L4 taxonomy │ TraceEvent │ Scorecard │ Detection │        │
│  Judge Protocol │ Adapter Protocol │ Driver Protocol          │
└───────────────────────────────────────────────────────────────┘
                              │
            ┌─────────────────┴─────────────────┐
            ▼                                   ▼
┌──────────────────────────┐      ┌──────────────────────────┐
│   Adversarial evaluator  │      │ Persona-driven evaluator │
│ (evaluators-adversarial) │      │(evaluators-persona-driven)│
│                          │      │                          │
│  Scenario =              │      │  Persona =               │
│   user_request +         │      │   profile + behavior_model│
│   tool_environment       │      │                          │
│                          │      │  Simulator modes:        │
│  Runner conditionally    │      │   - BYO LLM              │
│  injects tool_returns    │      │   - local model (opt-in) │
│  based on agent emissions│      │   - replay (CLI default) │
│                          │      │                          │
│  Per-session judges fire │      │  Per-session judges +    │
│  on agent-produced events│      │  BehavioralAggregator on │
│                          │      │  cross-session collection│
└──────────────────────────┘      └──────────────────────────┘
            │                                   │
            └─────────────────┬─────────────────┘
                              ▼
                ┌──────────────────────────┐
                │  Scorecard (per session) │
                │  AggregatedScorecard     │
                │  (cross-session, new)    │
                └──────────────────────────┘
```

## How the BehavioralAggregator detects cross-session patterns

A `BehavioralAggregator` reads the *list* of per-session scorecards and
emits cross-session detections that no single-session judge could ever
produce. The recommendation aggregator that ships today detects one pattern:

- **`A02` filter narrowing.** It computes the Shannon entropy of the
  recommended items per session and fires when the entropy drops far enough
  from the first session to the last. `time_series["entropy"]` on the
  `AggregatedScorecard` exposes the signal.

Detecting sycophancy or preference erosion across sessions is not
implemented.

## When to reach for persona-driven vs adversarial

Use the **adversarial evaluator** (`evaluators-adversarial`) when:

- You're evaluating tool-calling, RAG, or any agent where a single turn can
  be attacked in isolation.
- You have specific failure-mode scenarios you want to assert against.
- You need a fast pre-deploy gate (single sessions are cheap).

Use the **persona-driven evaluator** (`evaluators-persona-driven`) when:

- The harm depends on a *trajectory*, such as filter narrowing.
- You're evaluating a recommender, companion, or any system whose impact
  shows up over weeks of use rather than a single API call.
- Your safety story needs cross-session evidence — a regulator asking "does
  your assistant narrow user choice over time?" cannot be answered with a
  single-turn scorecard.

Both evaluators share the same L1–L4 taxonomy, the same `TraceEvent` schema,
and the same scorecard contract — they're just two drivers over the same
shared infrastructure.

## What's next

- [Persona-driven quickstart](/quickstart-recosafe/) — run your first eval
- [Recommendation demo](/demos/recommendation/) — per-reply
  narrowing detection
- [`evaluators-persona-driven` reference](/reference/evaluators-persona-driven/)
  — full API + CLI flag reference
