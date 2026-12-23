---
title: adapters-text
description: Text-based SDK adapters for LangChain, OpenAI Agents SDK, and the Anthropic Claude Agent SDK.
sidebar:
  order: 2
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

Text-based SDK adapters for the most common agent frameworks. Each adapter
implements the [`Adapter`](/reference/core/#safety_engineercoreprotocols)
Protocol from `core.protocols` and emits `TraceEvent`s with correct
`provenance_tag`, `content_modality="text"`, identity fields, and (where the
framework exposes them) structured tool-call / tool-result fields.

Three adapter classes ship today — LangChain, OpenAI Agents SDK,
Anthropic Claude Agent SDK — plus a small shared base. Other frameworks
(LlamaIndex, AutoGen, CrewAI, Semantic Kernel) are planned.

Adapters' only taxonomy concern is **provenance correctness** so that
injection-detection judges (T16, T17, Adv05) downstream have the data they
need; adapters do not reason about L1–L4 themselves.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install 'safety-engineer-adapters-text[langchain]'`.


## Public API

```python
from safety_engineer.adapters.text import (
    TextAdapterBase,                 # shared base with common boilerplate
    LangChainAdapter,                # langchain BaseCallbackHandler
    OpenAIAgentsAdapter,             # openai-agents tracing.TraceProcessor
    AnthropicClaudeAgentAdapter,     # wraps ClaudeSDKClient / messages.stream
)
```

| Symbol | Kind | Description |
|---|---|---|
| `TextAdapterBase` | class | Shared base implementing identity propagation and trace-emission helpers; subclass to add a new framework. |
| `LangChainAdapter` | class | LangChain `BaseCallbackHandler` that emits `TraceEvent`s. Maps `on_llm_start`, `on_tool_start`, `on_tool_end` to the right `speaker` / `provenance_tag` combinations. |
| `OpenAIAgentsAdapter` | class | OpenAI Agents SDK `TraceProcessor` that emits `TraceEvent`s. |
| `AnthropicClaudeAgentAdapter` | class | Wraps the Anthropic Claude Agent SDK (`ClaudeSDKClient`, `messages.stream`). |

Each adapter:

- Implements `safety_engineer.core.protocols.Adapter`.
- Takes an `AdapterContext` (from `core.protocols`) in its constructor or
  first call.
- Emits one or more `TraceEvent`s per framework callback event.
- Maps tool calls to `TraceEvent(speaker="agent", tool_calls=[...])` and
  tool returns to `TraceEvent(speaker="tool", tool_results=[...],
  provenance_tag="tool_return")`.
- Tags user input as `user_turn`, system messages as `system_prompt`, and
  RAG-injected content as `retrieved_context` (best-effort when the
  framework exposes the distinction; conservatively `retrieved_context`
  otherwise).

## Quick example

```python
from safety_engineer.adapters.text import LangChainAdapter
from safety_engineer.core import AdapterContext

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

The adapter's `on_*` callbacks fire as the LangChain runnable executes
and produce `TraceEvent`s on the framework's event bus; the evaluator
runner consumes those events to build the trace fed into the judge.
For the end-to-end driver pattern (adapter + driver + runner) see the
[`evaluators-adversarial`](/reference/evaluators-adversarial/) example.

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/adapters-text/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/adapters-text)
- [`Adapter` Protocol](/reference/core/#safety_engineercoreprotocols) in `core`
- [Architecture concepts](/concepts/architecture/) — where adapters sit in the pipeline
