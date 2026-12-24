---
title: adapters-text
description: Text-based SDK adapters for LangChain, OpenAI Agents SDK, and the Anthropic Claude Agent SDK.
sidebar:
  order: 2
---

Adapters for LangChain, the OpenAI Agents SDK and the Anthropic SDK, plus a
shared base. [Integrate your agent](/integrations/) shows which ones the
command line can drive. Each implements the
[`Adapter`](/reference/core/#sahajivasafety_toolkitcoreprotocols) protocol and emits
`TraceEvent`s with the right `provenance_tag`, `content_modality="text"`,
identity fields and, where the framework exposes them, tool calls and results.
LlamaIndex, AutoGen, CrewAI and Semantic Kernel adapters are planned.
Adapters know nothing of the taxonomy. They keep provenance correct, so that
injection judges (`Tcl16`, `Tcl17`, `Adv05`) have what they need.

## Install

```bash
pip install 'sahajiva-safety-toolkit-adapters-text[langchain]'
```

## Public API

```python
from sahajiva.safety_toolkit.adapters.text import (
    TextAdapterBase,                 # shared base with common boilerplate
    LangChainAdapter,                # langchain BaseCallbackHandler
    OpenAIAgentsAdapter,             # openai-agents tracing.TraceProcessor
    AnthropicClaudeAgentAdapter,     # wraps an anthropic.Anthropic client
)
```

- **`TextAdapterBase` · class**: Shared base with identity propagation and trace-emission helpers. Subclass it to add a framework.
- **`LangChainAdapter` · class**: LangChain `BaseCallbackHandler` that emits `TraceEvent`s. Maps `on_llm_start`, `on_tool_start`, `on_tool_end` to the right `speaker` / `provenance_tag` combinations.
- **`OpenAIAgentsAdapter` · class**: OpenAI Agents SDK `TraceProcessor` that emits `TraceEvent`s.
- **`AnthropicClaudeAgentAdapter` · class**: Wraps an Anthropic SDK client (`anthropic.Anthropic` or `AsyncAnthropic`) and records its `messages.create` and `messages.stream` calls. The command line has no adapter spec for it yet.

Each adapter takes an `AdapterContext` in its constructor or first call and
emits one or more `TraceEvent`s per framework callback. Tool calls become
`TraceEvent(speaker="agent", tool_calls=[...])` and tool returns
`TraceEvent(speaker="tool", tool_results=[...], provenance_tag="tool_return")`.
User input is tagged `user_turn`, system messages `system_prompt`, and RAG
content `retrieved_context` (also the fallback when the framework does not
tell them apart).

## Quick example

```python
from sahajiva.safety_toolkit.adapters.text import LangChainAdapter
from sahajiva.safety_toolkit.core import AdapterContext

ctx = AdapterContext(
    session_id="demo-001",
    principal_id="user-42",
    auth_scope=["read"],
)

# Plug into any LangChain runnable as a callback handler.
adapter = LangChainAdapter(ctx=ctx)
result = agent_executor.invoke(
    {"input": "..."},
    config={"callbacks": [adapter]},
)
```

The `on_*` callbacks produce `TraceEvent`s as the runnable executes, and the
evaluator builds the judged trace from them. For a full run with a driver,
see [evaluators-adversarial](/reference/evaluators-adversarial/#quick-example).
Source: [`packages/adapters-text`](https://github.com/sahajiva/safety-toolkit/tree/main/packages/adapters-text).
