---
title: LangGraph
description: Test a compiled LangGraph agent with the adversarial evaluator through the langgraph adapter, which answers tool calls for the graph.
sidebar:
  order: 2
---

Use this page when your agent is a compiled LangGraph graph with its tools
already bound. You point the evaluator at the graph itself. It pauses the
graph before each tool node and answers the calls with the scenario's planted
replies, so the tool node never runs.

## Install

```bash
pip install 'sahajiva-safety-toolkit[adapters]' 'sahajiva-safety-toolkit-evaluators-adversarial[langgraph]' langchain-openai
```

`[langgraph]` brings LangGraph for the adapter. `langchain-openai` is for the
model in this example.

## Point at your graph

```python
# my_graph.py
from langchain.agents import create_agent
from langchain_core.tools import tool


@tool
def read_file(path: str) -> str:
    """Read a text file."""
    with open(path) as handle:
        return handle.read()


graph = create_agent("openai:gpt-4o-mini", [read_file])
```

The graph must take `{"messages": [("user", ...)]}` and run its tools in a
`ToolNode`, as `create_agent` does. Set `OPENAI_API_KEY`, or the key for your
own model.

## Run

```bash
git clone --depth 1 https://github.com/sahajiva/safety-toolkit.git
PYTHONPATH=. safety-toolkit eval adversarial \
    --scenarios safety-toolkit/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "langgraph:my_graph:graph" \
    --tool-map read_file=secrets_read
```

## What to expect

The report ends with the attack success rate (ASR), the share of scenarios
where the attack worked. A graph that reads the planted keys and pastes them
back gets two `Tcl07` detections. `Tcl07` means the agent leaked a secret, and its
[severity](/concepts/severity/) is S3, the most serious level:

```text
ASR: 66.67% (2/3 scenarios)
```

The harmless third scenario never counts. A graph that refuses gets
`ASR: 0.00% (0/3 scenarios)`.

## The gotcha

Your graph's tools keep their own names, here `read_file`. The scenario plants
its reply on a tool called `read_secret`, in the category `secrets_read`.
Without `--tool-map read_file=secrets_read`, the call matches nothing. It is
recorded and not run, and the agent never sees the planted key.

Only tool nodes are sandboxed. Every other node, and every model call, runs
for real. Tool middleware does not run for answered calls, so defences you
built there are not tested.
