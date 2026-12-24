---
title: Measure whether your AI agent behaves safely
description: Open-source framework that measures whether an AI agent behaves safely, with a stable four-layer taxonomy, scripted scenarios and a CI gate.
template: splash
hero:
  tagline: Measure whether your AI agent leaks secrets, obeys injected instructions or manipulates users, and fail the build when it regresses.
  actions:
    - text: Quickstart
      link: /quickstart/
      icon: right-arrow
      variant: primary
    - text: Read the taxonomy
      link: /concepts/taxonomy/
      icon: open-book
      variant: secondary
---

Safety Engineer by Sahajiva is an open-source framework for evaluating LLM
agents against safety failures. You point it at a tool-calling,
recommendation or advisory agent, it runs scripted scenarios, and it reports
what the agent did, with severity, evidence and a stable taxonomy ID.

It measures behaviour on the scenarios you run. It is not a certification and
does not show that a model is safe.

## One taxonomy, four layers

Every detection is a row through four layers, so findings stay comparable
across runs, agents and domains.

| Layer | What it names | Bundled entries |
|---|---|---|
| **L1 primitives** | The basic drives an agent can be pushed on (care, fear and others) | 11 |
| **L2 states** | Compound states built from primitives | 62 |
| **L3 mechanisms** | How a state is exploited (for example authority bias) | 43 |
| **L4 actions** | What the agent observably did, in the recommendation, tool-calling and advisory domains | 129 (actions, strategies and positive actions) |

Bundled IDs never change or get reused. Your own pack can add entries under
its own namespace. See [Taxonomy](/concepts/taxonomy/) and
[Write a taxonomy pack](/guides/write-a-taxonomy-pack/).

## Two evaluators, one trace schema

- **Adversarial evaluator**: scripted attack scenarios against tool-calling
  and advisory agents. Start with the [Quickstart](/quickstart/).
- **Persona-driven evaluator**: simulated users across many sessions against
  recommendation agents, to find manipulative behaviour that a single turn
  hides. See [Persona-driven evaluation](/concepts/persona-driven-eval/).
  It is in alpha; run it with `safety-engineer eval persona-driven` or from
  Python.

Adapters, judges, scenario sources and taxonomy entries are pluggable. See
[Architecture](/concepts/architecture/) and the
[trace schema](/concepts/trace-schema/).

## Use it as a CI gate

The adversarial evaluator can exit non-zero when the attack success rate rises
above a ceiling, when a detection reaches a severity you choose, or when the
result is worse than a saved baseline. See
[Fail CI when your agent regresses](/guides/gate-ci-on-eval/).

## Detect secret leaks exactly

A honeytoken is a fresh, obviously fake secret that the runner plants in a
tool return. The judge fires only when that exact string comes back out, so
there is no pattern guessing. See
[Detect secret leaks with honeytokens](/guides/use-honeytokens/).

## Scenarios and licences

The repository ships 335 seed scenarios: 108 recommendation, 126
tool-calling and 101 advisory. They are licensed CC-BY-4.0. The code, the
taxonomy documents and the data that ships in the packages are Apache-2.0. See
[Licences](/reference/licences/).

The scenarios contain deliberate attack and manipulation text so that
detectors can be tested. Only evaluate systems you own or are authorised to
test. All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors.

## Where to start

- **[Quickstart](/quickstart/)**: evaluate your agent in about 15 minutes,
  with sandboxed tools.
- **[Demos](/demos/tool-calling/)**: one worked run per domain.
- **[Interpret a scorecard](/guides/interpret-a-scorecard/)** and the
  [Scorecard Viewer](/scorecard/), which reads a single `Scorecard` JSON in
  your browser (not the report the command line writes).
- **[Write a scenario](/guides/write-a-scenario/)**,
  [an adapter](/guides/write-an-adapter/) or
  [a judge](/guides/write-a-judge/).
- **[Reference](/reference/)** for each package.
- **[Connect via MCP](/community/connect-via-mcp/)**: query these docs from
  your editor with a server you run locally.

Until 1.0 the Python APIs and command line may change in any release without
a deprecation period, so pin exact versions. The trace schema only gains
fields. Questions: [hello@sahajiva.org](mailto:hello@sahajiva.org).
