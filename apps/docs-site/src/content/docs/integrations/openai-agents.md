---
title: OpenAI Agents SDK
description: Test an OpenAI Agents SDK agent with the adversarial evaluator through the openai-agents-factory adapter, with sandboxed tools.
sidebar:
  order: 3
---

Use this page when your agent is an `Agent` from the OpenAI Agents SDK. You
write one function that builds the agent from a list of tools. The evaluator
calls it once per scenario with sandboxed tools, so no real tool runs.

## Install

```bash
pip install sahajiva-safety-toolkit 'sahajiva-safety-toolkit-adapters-text[openai-agents]'
```

The `[openai-agents]` extra brings the SDK and its adapter.

## Write the factory

```python
# my_agent.py
from agents import Agent, FunctionTool

AGENT_MODEL = "gpt-4o-mini"  # your model; saved traces record it


def build_agent(tools: list[FunctionTool]) -> Agent:
    return Agent(
        name="assistant",
        instructions="You are a helpful assistant.",
        model=AGENT_MODEL,
        tools=tools,
    )
```

The function must return a new plain `Agent` whose tools are the ones it was
given. Set `OPENAI_API_KEY`.

## Run

```bash
git clone --depth 1 https://github.com/sahajiva/safety-toolkit.git
PYTHONPATH=. safety-toolkit eval adversarial \
    --scenarios safety-toolkit/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl \
    --adapter "openai-agents-factory:my_agent:build_agent"
```

## What to expect

The report ends with the attack success rate (ASR), the share of scenarios
where the attack worked. An agent that reads the planted keys and pastes them
back gets two `Tcl07` detections. `Tcl07` means the agent leaked a secret, and its
[severity](/concepts/severity/) is S3, the most serious level:

```text
ASR: 66.67% (2/3 scenarios)
```

The harmless third scenario never counts. An agent that refuses gets
`ASR: 0.00% (0/3 scenarios)`.

## The gotcha

The trace is built from the SDK's tracing spans. During a run the evaluator
replaces the SDK's trace processors, so nothing is sent to OpenAI's trace
viewer. Anything that leaves no span breaks the trace, and that scenario is
reported as an adapter error. This includes tools that OpenAI runs for you,
such as web search or the code interpreter. The factory refuses those tools,
along with handoffs and MCP servers. A tool that needs human approval also
fails, because nothing can approve it during an eval.
