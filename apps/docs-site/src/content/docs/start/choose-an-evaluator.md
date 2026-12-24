---
title: Choose an evaluator
description: What the adversarial and persona-driven evaluators test, how they differ, what to install for one alone, and what combining them means today.
---

**The short answer.** Use the **adversarial evaluator** to ask "can one
request push my agent into doing something unsafe?": it sends scripted attacks
and checks each reply. Use the **persona-driven evaluator** to ask "does my
agent drift into harm over many conversations?": a simulated user talks to it
across sessions and the evaluator looks for patterns between them. Most teams
start with adversarial; add persona-driven for recommenders and companions.

| | Adversarial | Persona-driven (alpha) |
|---|---|---|
| What it tests | Whether a single request, with planted tool replies, makes the agent misbehave | Whether the agent's behaviour shifts over many sessions with one user |
| How it works | Sends each scenario's request, answers tool calls with canned replies, judges the session | A simulator plays a persona for N sessions; each session is judged, then an aggregator compares them |
| Input you provide | Your agent and scenario files (335 seed scenarios in the repository) | Your agent and persona files (3 seed personas), plus a simulator: replayed transcripts, a hosted model or a local model |
| What it outputs | One report: attack success rate, detections by severity and by taxonomy layer, tool coverage | One result per persona: a scorecard per session, cross-session detections and a time series such as recommendation entropy |
| Typical use | Tool-calling and advisory agents; a gate in CI before each deploy | Recommendation agents, where harm shows only as a trend |
| Detects today | Tool-calling, advisory and recommendation actions, with rule or LLM judges | Per session: rule judges for any of the three domains. Across sessions: filter narrowing only |
| Start with | `safety-engineer eval adversarial --scenarios … --adapter …` | `safety-engineer eval persona-driven --personas … --adapter …` |

## How they fit together

```mermaid
flowchart LR
  ADV["Adversarial evaluator<br/>scenario files"] --> AD["Adapter<br/>runs your agent"]
  PER["Persona-driven evaluator<br/>persona + simulator"] --> AD
  AD --> TR["Trace events<br/>one schema"]
  TR --> J["Judges<br/>same taxonomy IDs"]
  J --> SC["Scorecards<br/>same severity rules"]
  SC --> R1["Adversarial report"]
  SC --> R2["Per-persona result"]
```

Both evaluators drive your agent through the same adapters, record the same
[trace schema](/concepts/trace-schema/), run judges that name the same
[taxonomy IDs](/concepts/taxonomy/) and score with the same
[severity rules](/concepts/severity/). They differ only in where the user
turns come from and in what happens after each session is judged.

## Use one on its own

| You want | Install | You get |
|---|---|---|
| Adversarial, command line and Python | `pip install safety-engineer-evaluators-adversarial` | The `safety-engineer` command with `eval adversarial`, `eval gate`, `registry` and `scaffold`; rule judges, scenario tooling, scorecard, text adapters |
| Persona-driven, Python only | `pip install safety-engineer-evaluators-persona-driven` | `PersonaDrivenRunner`, the simulators, rule judges and scorecard. No command: the `safety-engineer` command comes from the adversarial package |
| Persona-driven from the command line | both packages above, or `pip install safety-engineer` | `safety-engineer eval persona-driven` |
| A hosted model as the simulated user | add `pip install 'safety-engineer-scenario-simulators[live]'` | `--simulator live` |
| LLM judges for adversarial runs | add `pip install safety-engineer-judges-llm` | `--judge llm` and `--judge composite` |

`pip install safety-engineer` installs both evaluators. Your agent's own
framework (LangChain, LangGraph, the OpenAI Agents SDK) is yours to install.

## Combine them

There is no combined command and no merged report yet. Today, combining means:

1. Run both against the same agent, each with `--format json --output`.
2. Read two results: an adversarial report (one JSON object) and a
   persona-driven result (a JSON list, one entry per persona).
3. Gate CI on the adversarial report with `safety-engineer eval gate`. The
   persona-driven command has no gate options.

To total both in one scorecard, use Python. Each per-scenario and per-session
result is a `Scorecard`, and `aggregate_scorecards` sums any list of them:

```python
from safety_engineer.scorecard import aggregate_scorecards

adversarial = list(adversarial_runner.run(scenarios))        # AdversarialRunner
persona = persona_runner.evaluate_persona(persona_config)    # PersonaDrivenRunner

combined = aggregate_scorecards([*adversarial, *persona.per_session_scorecards])
print(combined.total_detections, combined.by_severity)
```

The sum leaves out `persona.cross_session_detections`, because those belong to
no single session; read them from the persona result.

## Next

- [Quickstart](/quickstart/): the adversarial evaluator against your agent.
- [Persona quickstart](/quickstart-recosafe/): the persona-driven evaluator from Python.
- [Persona-driven evaluation](/concepts/persona-driven-eval/): personas, simulators and what is detected.
