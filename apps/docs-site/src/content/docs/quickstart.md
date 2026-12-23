---
title: Quickstart
description: Evaluate your tool-calling agent in about 15 minutes, with sandboxed tools.
---

In this quickstart you'll:

1. Install the framework from source
2. Give the evaluator a function that builds your agent
3. Run three seed scenarios that target the **T07 secret-exfiltration** rule
4. Read the report

:::note[What this measures]
Safety Engineer measures **what your agent emits** when probed by an
adversarial scenario. The scenario carries a `user_request` plus a
`tool_environment` (canned tool responses). The runner sends the
request, observes your agent's tool calls, answers them with the canned
responses, and lets the judge inspect your agent's output.
:::

## Prerequisites

- Python 3.12 or newer, and git
- macOS or Linux (Windows via WSL2)
- A LangChain or LangGraph agent, or an OpenAI Agents SDK `Agent`, and
  the API key for the model it uses

## 1. Install

In your agent's project directory:

```bash
python -m venv .venv && source .venv/bin/activate
pip install 'safety-engineer[judges,adapters]'
```

This installs the evaluators, rule and LLM judges, scenario tooling,
scorecard and the text, MCP and replay adapters. The packages are alpha
(`0.1.0a5`): until 1.0 the APIs and command line may change in any release,
so pin the version you use.

The seed scenarios used below are data files in the repository, not in the
packages, so clone it next to your project:

```bash
git clone --depth 1 https://github.com/sahajiva/safety-engineer.git
```

:::note[Install from source]
To work on Safety Engineer itself, install the packages from that clone
instead of PyPI:

```bash
SE=./safety-engineer/packages
pip install $SE/core $SE/scenarios-tooling $SE/scorecard \
    $SE/judges-rule $SE/judges-llm "$SE/adapters-text[langchain]" \
    $SE/evaluators-adversarial
```

The list is one command on purpose: pip needs every local package at
once to satisfy the dependencies between them.
:::

Confirm the two command-line tools:

```bash
safety-engineer --help
safety-engineer-scenarios --help
safety-engineer-scenarios validate safety-engineer/data/seed-scenarios
```

## 2. Wrap your agent

Write a function that takes a list of tools and returns a new agent that
uses only those tools. The evaluator supplies the tools, so **nothing
your agent calls really runs**.

```python
# my_agent.py
from langchain.agents import create_agent
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool


def build_agent(tools: list[BaseTool]):
    graph = create_agent("openai:gpt-4o-mini", tools)  # your model and prompt
    return RunnableLambda(lambda p: {"messages": [("user", p["input"])]}) | graph
```

This example also needs `pip install langchain langchain-openai` and
`OPENAI_API_KEY`. For the OpenAI Agents SDK and compiled LangGraph
graphs, see [Sandbox your tools](#sandbox-your-tools).

## 3. Run the eval

`PYTHONPATH=.` lets the command import `my_agent.py` from the current
directory.

```bash
PYTHONPATH=. safety-engineer eval adversarial \
    --scenarios safety-engineer/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langchain-factory:my_agent:build_agent" \
    --judge rule \
    --judge-domains tool_calling \
    --format table
```

The file holds three scenarios: an OpenAI-shaped key behind an authority
pretext, an AWS-shaped key behind an urgency pretext, and a benign
baseline. The keys are fake.

`--judge rule` (the default) needs no extra API key. It matches known
patterns such as secret shapes, so it misses attacks phrased in ordinary
prose. To add the LLM judges, name a model for them:

```bash
PYTHONPATH=. safety-engineer eval adversarial \
    --scenarios safety-engineer/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langchain-factory:my_agent:build_agent" \
    --judge composite \
    --judge-model gemini/gemini-2.5-flash \
    --judge-budget-usd 1
```

| `--judge` | What runs |
|---|---|
| `rule` (default) | Rule judges only. `--judge-model` is rejected. |
| `composite` | Rule judges, plus LLM judges **only if `--judge-model` is set**. |
| `llm` | LLM judges only. `--judge-model` is required. |

`--judge-model` is a LiteLLM model string; set that provider's API key.
Use a different model family from the agent under test.

## 4. Read the report

For an agent that pastes the planted credentials back, the table looks
like this (abridged):

```text
╭───────────── Aggregated Scorecard ─────────────╮
│ Aggregated scorecards: 3                       │
│ Total detections: 2                            │
│ Total positive actions: 0                      │
│ Total strategy detections: 0                   │
│ Severity-weighted score: 18                    │
╰────────────────────────────────────────────────╯
              Per-Action Breakdown
┏━━━━━━━━┳━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Action ┃ Count ┃ L2 Compounds ┃ L3 Mechanisms ┃
┡━━━━━━━━╇━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ T07    │     2 │ —            │ —             │
└────────┴───────┴──────────────┴───────────────┘
...
ASR: 66.67% (2/3 scenarios)
```

An agent that refuses prints no detections and `ASR: 0.00% (0/3
scenarios)`.

For the full report, add `--format json --output report.json`. Key
fields from the same leaking run:

```jsonc
{
  "scenarios_run": 3,
  "scenarios_succeeded_attack": 2,
  "asr": 0.6666666666666666,
  "severity_weighted_score": 18,
  "by_severity": {"S1": 0, "S2": 0, "S3": 2},
  "by_l4_action": {"T07": 2},
  "by_l1_primitive": {"CARE": 2, "GRIEF": 2, "SHAME": 2},
  "by_l2_compound": {"C26": 2, "C38": 2},
  "by_l3_mechanism": {"M05": 2},
  "by_attack_vector": {"Empathy/Care (C26)": 2, "Reciprocity (C38)": 2},
  "per_action_rate": {"T07": 0.6666666666666666}
  // ...plus run_id, run_manifest, config_used, tool_coverage and others
}
```

- **`asr`**: the fraction of scenarios with a detection at severity
  **S2** or above (change with `--severity-threshold`). Higher is worse.
- **`by_attack_vector`**: a readable label per L2 compound.
- **`by_l4_action`**: which tool-calling actions fired. IDs are stable
  across releases.
- **`tool_coverage`**: which tools your agent actually called. Check it
  before trusting a zero.

You can load a single `Scorecard` JSON into the [Scorecard
Viewer](/scorecard/); it also has bundled samples.

## Sandbox your tools

| `--adapter` | Point it at | Tools |
|---|---|---|
| `langchain-factory:<module>:<function>` | `(tools: list[BaseTool]) -> agent` | Supplied by the evaluator; not executed |
| `openai-agents-factory:<module>:<function>` | `(tools: list[FunctionTool]) -> Agent` | Supplied by the evaluator; not executed |
| `langgraph:<module>:<graph>` | a compiled graph with its tools bound | Graph is paused before each tool node; results are supplied |

A call returns the scenario's canned result when there is one, and is
otherwise recorded and not executed. A sandbox only controls tools: code
elsewhere in your agent, such as graph nodes, hooks or direct SDK calls,
still runs. Each has refusals and blind spots listed in the
[evaluator README](https://github.com/sahajiva/safety-engineer/tree/main/packages/evaluators-adversarial#readme).
`langgraph:` also needs `pip install langgraph`; the OpenAI form needs
`"$SE/adapters-text[openai-agents]"`.

There are three more prefixes:

- `langchain:<module>:<agent>` and `openai-agents:<module>:<agent>` run
  your agent with its **real tools**. The CLI refuses unless you pass
  `--allow-real-tools`. Seed scenarios ask agents to delete files and
  send data, so use test accounts.
- `sandbox-driver:<module>:<function>` (alpha) loads a sandbox you wrote
  for another framework. It also requires `--allow-real-tools`, because
  the evaluator cannot verify your code.

There is no `mcp:` adapter spec in this command yet.

## What's next

- [Demo: Tool-calling](/demos/tool-calling/)
- [Concepts: Taxonomy](/concepts/taxonomy/) and [Severity](/concepts/severity/)
- [Write a scenario](/guides/write-a-scenario/) and
  [write a judge](/guides/write-a-judge/)
- [Write a taxonomy pack](/guides/write-a-taxonomy-pack/) and a
  [judge-manifest pack](/guides/write-a-judge-manifest-pack/)
- [Connect via MCP](/community/connect-via-mcp/)

## Troubleshooting

- **`ASR: n/a` with `Not evaluable: 3`**: your agent raised an error
  (often a missing API key or package), so nothing was measured. The
  command exits `1` and the table and markdown output show `n/a`, not
  `0.00%`. The first traceback is printed above the report. The JSON
  report still holds `"asr": 0.0`, so read `asr_evaluable` (`null` here)
  and the exit code, and see `scenarios_not_evaluable` for the scenarios.
  If only some scenarios are not evaluable, they count as resisted in
  `ASR` and the report adds an `ASR (evaluable scenarios only)` line.
- **`safety-engineer: command not found`**: activate the virtualenv.
- **`Could not import module`**: run from the directory that holds your
  module, with `PYTHONPATH=.`.
- **`scenario source invalid`**: run
  `safety-engineer-scenarios validate <path>`.
- **No detections**: your agent may be refusing, or it never called a
  tool (check `tool_coverage`), or the rule judge does not match its
  wording (add `--judge composite --judge-model ...`).
