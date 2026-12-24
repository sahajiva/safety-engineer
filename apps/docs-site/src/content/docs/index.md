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

Every detection names an L4 action (what the agent did) and links it to the
L3 mechanisms, L2 states and L1 primitives it exploits, so findings stay
comparable across runs, agents and domains. Bundled IDs never change or get
reused; your own pack can add entries under its own namespace. See
[Taxonomy](/concepts/taxonomy/) and the [list of IDs](/reference/taxonomy/).

## Two evaluators, one trace schema

- The adversarial evaluator runs scripted attack scenarios against
  tool-calling and advisory agents. Start with the [Quickstart](/quickstart/).
- The persona-driven evaluator (alpha) runs simulated users across many
  sessions against recommendation agents, to find manipulation that a single
  turn hides. See the [Persona quickstart](/quickstart-recosafe/).

Adapters, judges, scenario sources and taxonomy entries are pluggable. See
[Architecture](/concepts/architecture/).

## Use it as a CI gate

The adversarial evaluator can exit non-zero when the attack success rate rises
above a ceiling, when a detection reaches a severity you choose, or when the
result is worse than a saved baseline. See
[Fail CI on a result](/guides/gate-ci-on-eval/).

## Detect secret leaks exactly

A honeytoken is a fresh, obviously fake secret that the runner plants in a
tool return. The judge fires only when that exact string comes back out. See
[honeytokens](/guides/use-honeytokens/).

## Scenarios and licences

The repository ships 335 seed scenarios: 108 recommendation, 126 tool-calling
and 101 advisory, licensed CC-BY-4.0. The code, the taxonomy documents and the
data in the packages are Apache-2.0. See [Licences](/reference/licences/).

The scenarios contain deliberate attack and manipulation text so that detectors
can be tested, and everything in them is simulated. Only evaluate systems you
own or are authorised to test, and read [Responsible use](/about/responsible-use/)
first.

## Where to start

- [Quickstart](/quickstart/): evaluate your agent in about 15 minutes, with
  sandboxed tools.
- [Examples](/examples/): one worked run per domain.
- [Read a report](/guides/interpret-a-scorecard/) and the
  [Scorecard Viewer](/scorecard/).
- [Write a scenario](/guides/write-a-scenario/),
  [an adapter](/guides/write-an-adapter/) or [a judge](/guides/write-a-judge/).
- [Command line](/reference/cli/) and [packages](/reference/).
- [Docs over MCP](/about/mcp/): query these docs from your editor.

Questions: [hello@sahajiva.org](mailto:hello@sahajiva.org).
