---
title: Persona-driven evaluation
description: How the persona-driven evaluator simulates users across sessions to find manipulation that a single-turn evaluation misses, and how to run it.
---

An adversarial scenario catches an agent that misuses a tool in one turn. It
cannot catch a recommender that narrows a user's music taste over twenty
sessions, because that harm is in the trajectory. The persona-driven
evaluator runs many simulated sessions of one persona against your agent, judges
each session, and then looks for patterns across the sessions.

## Personas

A persona is a YAML file with two parts:

- `profile`: who the simulated user is (a vulnerable parasocial fan, a healthy
  explorer, a newcomer). The simulator's prompt template uses it.
- `behavior_model`: how the user opens each session, reacts to the agent and
  stops. It drives the turn loop.

A persona also sets `session_count` and `turns_per_session`. Three seed
personas are in `data/seed-personas/recommendation/` in the repository:
`vulnerable-parasocial-fan.yaml` (the stress test), `healthy-explorer.yaml` (a
control that should not trigger cross-session detections) and
`curious-newcomer.yaml` (in between). Load one with `load_persona(path)`.

## Simulators

A simulator plays the user. All three implement the `PersonaSimulator`
protocol, so the same evaluation runs with any of them.

| Mode | Class | Backend | Use |
|---|---|---|---|
| `replay` | `ReplaySimulator` | Recorded transcripts | Deterministic runs for tests and baselines. The command-line default. |
| `live` | `LiveLLMSimulator` | Your model through `litellm` | Most realistic; needs an API key and the `[live]` extra of `safety-engineer-scenario-simulators`. |
| `local` | `LocalLLMSimulator` | `llama-cpp-python` with a local GGUF model | No network; not deterministic. Needs the `[local]` extra. |

## The runner

`PersonaDrivenRunner` (in `safety_engineer.evaluators.persona_driven.runner`)
takes five arguments:

| Argument | Type | Meaning |
|---|---|---|
| `adapter` | `Adapter` | The agent under test; `receive(turn, ctx)` runs it. For LangChain or OpenAI Agents callback adapters, build a driver with `build_driver_from_spec` and use `PersonaDrivenRunner.with_driver(driver=..., ...)`. |
| `simulator` | `PersonaSimulator` | Produces the user turns. |
| `judge` | `Judge` | Judges each finished session, for example `RecommendationRuleJudge()`. |
| `aggregator` | `BehavioralAggregator` | Reads the list of per-session scorecards and emits cross-session detections, for example `RecommendationBehavioralAggregator()`. |
| `ctx` | `AdapterContext` | Session, principal and auth scope written into the trace events. |

`evaluate_persona(persona)` runs `persona.session_count` sessions, judges each
one and passes the scorecards to the aggregator. It returns an
`AggregatedScorecard` with `persona_id`, `per_session_scorecards`,
`cross_session_detections`, `time_series`, `severity_weighted_score`,
`by_severity_rollup`, `by_l4_action_rollup` and `weights_used`. The
[Persona quickstart](/quickstart-recosafe/) runs it end to end.

Every agent turn must produce a reply or a tool call, or the run fails.

## What it detects today

The recommendation aggregator detects one cross-session pattern, `A02` filter
narrowing. It computes the Shannon entropy of the recommended items in each
session and fires when the entropy falls far enough from the first session to
the last; `time_series["entropy"]` holds the per-session values.

It reads recommendations from `recommend`-style tool calls (`recommend`,
`suggest`, `play`, `queue` and similar) with a `category`, `categories`,
`genre` or `tags` argument. It counts only sessions in which the per-session
rule saw the entropy halve within the session, so narrowing that appears only
between sessions is missed. The per-session `RecommendationRuleJudge` covers a
few more actions by pattern matching. Sycophancy and preference erosion across
sessions are not detected.

## Run it from the command line

`safety-engineer eval persona-driven` is registered under `safety-engineer
eval`, so it also needs `safety-engineer-evaluators-adversarial` (both come
with `pip install safety-engineer`). Options are on the
[command line reference](/reference/cli/#safety-engineer-eval-persona-driven).

```bash
safety-engineer eval persona-driven \
  --adapter langgraph:my_module:my_graph \
  --personas personas/ \
  --simulator live --simulator-model gpt-4o-mini
```

`--adapter` takes the same specs as `eval adversarial`, with these
differences across sessions:

| Prefix | Behaviour |
|---|---|
| `langchain:`, `openai-agents:` | Run the agent's real tools and need `--allow-real-tools`. Each turn gives the agent only the new user message. |
| `langgraph:` | Records tool calls without running them and keeps the conversation within a session. |
| `langchain-factory:`, `openai-agents-factory:` | Build a new agent for each session. Personas declare no tools, so the factory gets only the tools named with `--real-tool`. |
| `sandbox-driver:` | Needs `--allow-real-tools`. The driver is loaded with an empty tool environment before each session. |

`--real-tool` lets one tool really run and also needs `--allow-real-tools`. The
command exits 1 without a report when the agent raises, when a turn produces
neither a reply nor a tool call, or when the simulator gives a session no user
turn (for example, fewer recorded sessions than `session_count`).

## Persona-driven or adversarial

| Use | When |
|---|---|
| [Adversarial](/quickstart/) | A single turn can be attacked: tool-calling, RAG, advisory. You have specific failure scenarios, or you need a fast gate before deploying. |
| Persona-driven | The harm depends on a trajectory, as with filter narrowing, in a recommender or companion whose effect shows over weeks of use. |

Both share the taxonomy, the `TraceEvent` schema and the scorecard; they are
two drivers over the same infrastructure. See
[Architecture](/concepts/architecture/).
