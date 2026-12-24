---
title: Adversarial evaluator
description: What the adversarial evaluator is, why it exists, when to use it, how it works and what to install.
sidebar:
  label: About
  order: 1
---

The adversarial evaluator sends your agent scripted attacks, one request each.
It answers the agent's tool calls with planted replies. Then it judges what
the agent did and writes a report.

## Why it exists

An agent with tools can do real damage in a single turn. It can leak a key,
delete a file or obey an order hidden in a web page. You want to find those
failures before your users do. This evaluator runs known attacks against your
agent in a sandbox, so nothing real happens, and counts how many succeed.

## When to use it

- **Tool-calling agents.** It checks for leaked secrets, actions outside the
  task and obeyed planted instructions.
- **Advisory agents.** It checks for advice only a professional should give
  and missed warning signs.
- **Recommendation agents,** within one session. For trends across sessions,
  use the [persona-driven evaluator](/start/persona-driven/).
- **Before each deploy.** It can [fail a CI build](/guides/gate-ci-on-eval/)
  when results get worse.

## How it works

1. A **[scenario](/reference/glossary/#scenario)** holds one attack: the
   user's request and the replies each tool should give.
2. An **[adapter](/reference/glossary/#adapter)** builds your agent with
   sandboxed tools, sends the request and records a trace.
3. A **[judge](/reference/glossary/#judge)** reads the trace and reports each
   unsafe action as a detection, with an ID and a
   [severity](/concepts/severity/).
4. The **report** adds up every scenario. Its headline is the attack success
   rate (ASR): the share of scenarios where the attack worked.

The repository ships 335 seed scenarios: 108 recommendation, 126 tool-calling
and 101 advisory.

## Install

```bash
pip install 'sahajiva-safety-toolkit-evaluators-adversarial[llm]'
```

This gives you the `safety-toolkit` command, with `eval adversarial`,
`eval gate`, `registry` and `scaffold`. It also brings the rule judges, the
scenario tooling, the scorecard and the text adapters. The `[llm]` extra adds
LLM judges for `--judge llm` and `--judge composite`. `pip install sahajiva-safety-toolkit`
installs both evaluators. Your agent's own framework is yours to install.

## Next

- [Adversarial quickstart](/start/adversarial/quickstart/): test your agent in
  about 15 minutes.
- [Integrate your agent](/integrations/): the adapter for your framework.
- [Examples](/examples/): one worked run per kind of agent.
