---
title: Measure whether your AI agent behaves safely
description: Open-source framework that tests AI agents for unsafe behaviour, with two evaluators, shared judges, a stable four-layer taxonomy and a CI gate.
template: splash
hero:
  tagline: An open-source framework that tests what your AI agent does under attack and over time, and reports each failure with evidence, severity and a stable ID.
  actions:
    - text: Choose an evaluator
      link: /start/choose-an-evaluator/
      icon: right-arrow
      variant: primary
    - text: Quickstart
      link: /quickstart/
      icon: open-book
      variant: secondary
---

Safety Engineer by Sahajiva runs your tool-calling, advisory or recommendation
agent through test cases and reports what it did wrong. It measures behaviour
on the cases you run; it does not certify that a model is safe.

| Part | What it does |
|---|---|
| [Adversarial evaluator](/start/choose-an-evaluator/) | Sends scripted attacks, one request each, and judges the replies |
| [Persona-driven evaluator](/concepts/persona-driven-eval/) (alpha) | Plays a simulated user over many sessions and looks for drift |
| [Judges](/guides/write-a-judge/) | Rule and LLM judges that label each failure |
| [Taxonomy](/concepts/taxonomy/) | Four layers of stable IDs, so results compare across runs and agents |
| [CI gate](/guides/gate-ci-on-eval/) | Fails the build when results cross a threshold or regress |

Adapters, judges, scenario sources and taxonomy entries are plug-ins; see
[Architecture](/concepts/architecture/).

The repository ships 335 seed scenarios (CC-BY-4.0): 108 recommendation, 126
tool-calling and 101 advisory. Code and taxonomy are Apache-2.0; see
[Licences](/reference/licences/). The scenarios contain deliberate attack and
manipulation text, all simulated. Only test systems you own or are authorised
to test, and read [Responsible use](/about/responsible-use/) first.

## Where to start

- [Choose an evaluator](/start/choose-an-evaluator/): which one answers your question.
- [Quickstart](/quickstart/): test your agent in about 15 minutes, with sandboxed tools.
- [Examples](/examples/): one worked run per kind of agent.
- [Read a report](/guides/interpret-a-scorecard/).
- [Docs over MCP](/about/mcp/): query these docs from your editor.

Questions: [hello@sahajiva.org](mailto:hello@sahajiva.org).
