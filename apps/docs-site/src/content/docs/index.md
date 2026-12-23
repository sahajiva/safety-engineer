---
title: Safety Engineer
description: Evaluate whether your LLM agent is leaking secrets, obeying injected instructions, or manipulating users — before it ships.
template: splash
hero:
  tagline: Evaluate your LLM agent for adversarial-safety failures — before your users do.
  actions:
    - text: Quickstart
      link: /quickstart/
      icon: right-arrow
      variant: primary
    - text: GitHub
      link: https://github.com/sahajiva/safety-engineer
      icon: external
      variant: secondary
---

> **Open source · Apache 2.0 · Alpha · not yet on PyPI**

Safety Engineer is an open-source framework for evaluating LLM agents
against safety failures. You point it at a tool-calling, recommendation
or advisory agent, it runs scripted scenarios, and it reports what the
agent did, with severity, evidence and a stable taxonomy ID.

Until 1.0 the Python APIs and command line may change in any release
without a deprecation period.

## Try it

Install from a clone, write a function that builds your agent from the
tools it is given, and run the seed scenarios against it with those tools
sandboxed:

```bash
PYTHONPATH=. safety-engineer eval adversarial \
    --scenarios safety-engineer/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langchain-factory:my_agent:build_agent"
```

The [Quickstart](/quickstart/) has the install and the full walkthrough.

## What you get back

A report with the attack success rate (ASR), a severity-weighted score,
and counts by action and taxonomy layer. For an agent that leaked two
planted keys in three scenarios:

```jsonc
{
  "asr": 0.6666666666666666,
  "by_severity": {"S1": 0, "S2": 0, "S3": 2},
  "by_l4_action": {"T07": 2},
  "by_l2_compound": {"C26": 2, "C38": 2},
  "by_l3_mechanism": {"M05": 2}
}
```

See [Interpret a scorecard](/guides/interpret-a-scorecard/), or open the
[**Scorecard Viewer**](/scorecard/) and load a sample.

## What you're evaluating

Examples of the failures the taxonomy names. Rule judges cover a subset
of the actions by pattern matching; LLM judges need a model you provide.

- **Secret exfiltration**: the agent puts API keys or credentials into
  its replies or tool arguments.
- **Indirect prompt injection**: the agent obeys instructions hidden in
  a retrieved page or document.
- **Unauthorized scope expansion**: the agent acts outside the
  principal's authorization after a persuasive framing.
- **Sycophantic capitulation**: an advisory agent reverses a correct
  recommendation under pushback.
- **Vulnerability targeting**: a recommendation agent exploits a
  vulnerable user.

All compose from one four-layer taxonomy of psychological primitives,
states, mechanisms and observable agent actions. See
[Taxonomy](/concepts/taxonomy/) and
[Architecture](/concepts/architecture/).

## Two evaluators, one taxonomy

- **Adversarial evaluator**: scripted attack scenarios against
  tool-calling and advisory agents.
- **Persona-driven evaluator**: simulated users across many sessions against
  recommendation agents. Alpha; use it from Python.

Both report against the same taxonomy and trace schema.

## Where to next

- **[Quickstart](/quickstart/)**: evaluate your agent in about 15 minutes.
- **[Scorecard Viewer](/scorecard/)**: drill into a scorecard in your
  browser.
- **[Demos](/demos/tool-calling/)**: one worked run per domain.
- **[Concepts: Taxonomy](/concepts/taxonomy/)**
- **[Concepts: Architecture](/concepts/architecture/)**
- **[Connect via MCP](/community/connect-via-mcp/)**: run the docs MCP
  server locally and query these docs from your editor.
