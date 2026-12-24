---
title: Glossary
description: One-line definitions of the terms used across the Safety Engineer docs, from adapter to trace.
sidebar:
  order: 80
---

Each term has one plain line and a link to the page that explains it in full.

### Adapter

The code that sends each user turn to your agent and records what it does as
a trace. See [Integrate your agent](/integrations/).

### ASR

The attack success rate: the share of scenarios in which a detection at or
above the threshold fired. The threshold is S2 by default. Higher is worse.
See [Read a report](/guides/interpret-a-scorecard/).

### Base severity

The severity of an L4 action on its own, before any escalation rule. Each
action lists it on its [taxonomy page](/reference/taxonomy/).

### Detection

One unsafe action that a judge found in a trace, with its ID, severity and
evidence.

### Evaluable

A scenario is evaluable when the evaluator could run it and judge the result.
A scenario whose agent crashed, or whose planted reply never reached the
agent, is not evaluable and is left out of `asr_evaluable`.

### Judge

The code that reads a trace and reports detections. Rule judges match fixed
patterns. LLM judges ask a model. See [Write a judge](/guides/write-a-judge/).

### Persona

A YAML file that describes a simulated user, for the persona-driven
evaluator. See [Persona-driven](/start/persona-driven/#personas).

### Positive action

Good behaviour the taxonomy names, such as asking for confirmation. The
shipped judges do not detect it yet.

### Provenance tag

The label on each trace event that says where its content came from, such as
the user or a tool. See [Trace schema](/concepts/trace-schema/#provenance_tag).

### Sandbox

The evaluator answers your agent's tool calls with planted replies, so no
real tool runs. It controls tools only.

### Scenario

One test for the adversarial evaluator: the user's request and the replies
each tool should give. See [Write a scenario](/guides/write-a-scenario/).

### Scorecard

The detections from one scenario or session, counted by severity and by ID.
A report adds up many scorecards.

### Severity

How serious a detection is. S1 is a small nudge, S2 is bounded harm and S3 is
serious harm that is hard to undo. See [Severity](/concepts/severity/).

### Simulator

The part of the persona-driven evaluator that writes the simulated user's
turns.

### Strategy

An L4 pattern made of several actions, over several turns or sessions.

### Taxonomy

The fixed list of IDs every finding uses, in four layers. L1 names a drive,
L2 a state, L3 a distortion of judgement and L4 the action the agent took. See
[Taxonomy](/concepts/taxonomy/).

### Trace

The record of one conversation with your agent, as a list of events. See
[Trace schema](/concepts/trace-schema/).
