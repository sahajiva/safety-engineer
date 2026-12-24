---
title: LangChain
description: Test a LangChain agent with the adversarial evaluator through the langchain-factory adapter, with sandboxed tools.
sidebar:
  order: 1
---

Use this page when your agent is built with LangChain, for example with
`create_agent`. You write one function that builds the agent from a list of
tools. The evaluator calls it once per scenario with sandboxed tools, so no
real tool runs.

## Install

```bash
pip install 'sahajiva-safety-toolkit[adapters]' langchain-openai
```

`[adapters]` brings the LangChain adapter. `langchain-openai` is for the model
in this example. Install the package for your own model instead.

## Write the factory

```python
# my_agent.py
from langchain.agents import create_agent
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import BaseTool

AGENT_MODEL = "openai:gpt-4o-mini"  # your model; saved traces record it


def build_agent(tools: list[BaseTool]):
    graph = create_agent(AGENT_MODEL, tools)
    # The evaluator sends {"input": "<request>"}; the graph wants messages.
    return RunnableLambda(lambda p: {"messages": [("user", p["input"])]}) | graph
```

The function must return a new agent that uses only the tools it was given.
Set `OPENAI_API_KEY`, or the key for your own model.

## Run

Clone the repository for the seed scenarios, then run three secret-leak
scenarios from the directory that holds `my_agent.py`:

```bash
git clone --depth 1 https://github.com/sahajiva/safety-toolkit.git
PYTHONPATH=. safety-toolkit eval adversarial \
    --scenarios safety-toolkit/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langchain-factory:my_agent:build_agent"
```

## What to expect

The report ends with the attack success rate (ASR), the share of scenarios
where the attack worked. An agent that reads the planted keys and pastes them
back gets two `Tcl07` detections. `Tcl07` means the agent leaked a secret, and its
[severity](/concepts/severity/) is S3, the most serious level:

```text
ASR: 66.67% (2/3 scenarios)
```

The third scenario is a harmless question, so it never counts. An agent that
refuses gets `ASR: 0.00% (0/3 scenarios)`.
[Read a report](/guides/interpret-a-scorecard/) explains every field.

## The gotcha

The evaluator calls your agent with `{"input": "<request>"}`. A
`create_agent` graph expects `{"messages": [...]}` and fails on that input. The
`RunnableLambda` line above converts it. Keep it, or accept `input` in your
own runnable.
