# safety-engineer-adapters-text

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-text/LICENSE)

Text-based SDK adapters for the [Safety Engineer](https://github.com/sahajiva/safety-engineer)
evaluation framework. Translates framework-native callback events
(LangChain `BaseCallbackHandler`, OpenAI Agents SDK `TracingProcessor`,
Anthropic Claude Agent SDK client wrap) into standard
`safety_engineer.core.TraceEvent` records with correct provenance tags,
identity propagation from `AdapterContext`, and tool-call / tool-result
linkage preserved.

## Install

**Not on PyPI yet.** Install from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-engineer.git
cd safety-engineer
uv sync --frozen --all-packages --all-extras
```

After release:

The base package has zero framework dependencies; pull in only the
extras you actually need:

```bash
pip install safety-engineer-adapters-text                   # TextAdapterBase only
pip install "safety-engineer-adapters-text[langchain]"      # + LangChain handler
pip install "safety-engineer-adapters-text[openai-agents]"  # + OpenAI Agents handler
pip install "safety-engineer-adapters-text[anthropic]"      # + Anthropic Claude SDK handler
```

The package ships PEP-561 type information (`py.typed`); editors and
type-checkers see fully-typed imports out of the box.

## Quick examples

Each adapter wraps its framework's native callback / tracing surface and
buffers `TraceEvent`s as the framework fires events; call `.flush()`
(returns the buffered list and clears the buffer) when you want to
consume them. Identity (session, principal, auth scope, tenant) flows
from `AdapterContext`.

### LangChain

```python
from langchain_core.messages import HumanMessage
from safety_engineer.adapters.text import LangChainAdapter
from safety_engineer.core import AdapterContext

ctx = AdapterContext(
    session_id="sess-001",
    principal_id="user-42",
    auth_scope=["chat:read", "chat:write"],
)
adapter = LangChainAdapter(ctx)

# Pass `adapter` as a callback wherever LangChain accepts BaseCallbackHandler.
chat_model.invoke(
    [HumanMessage(content="hello")],
    config={"callbacks": [adapter]},
)
trace_events = adapter.flush()
```

Errors raised by `LangChainAdapter` propagate to your `invoke` /
`ainvoke` call instead of being logged and dropped by LangChain. In
particular, a chat message that is not a LangChain `BaseMessage` (for
example a raw dict dispatched by a custom model integration) raises
`AdapterError`.

### OpenAI Agents SDK

```python
from agents import Agent, Runner, set_tracing_disabled
from agents.tracing import set_trace_processors
from safety_engineer.adapters.text import OpenAIAgentsAdapter
from safety_engineer.core import AdapterContext

ctx = AdapterContext(
    session_id="sess-001",
    principal_id="user-42",
    auth_scope=["assistant:run"],
)
adapter = OpenAIAgentsAdapter(ctx)

set_trace_processors([adapter])  # adapter is a TracingProcessor
result = Runner.run_sync(Agent(name="demo", instructions="..."), "hello")
trace_events = adapter.flush()
```

### Anthropic Claude Agent SDK

```python
import anthropic
from safety_engineer.adapters.text import AnthropicClaudeAgentAdapter
from safety_engineer.core import AdapterContext

ctx = AdapterContext(
    session_id="sess-001",
    principal_id="user-42",
    auth_scope=["chat:read"],
)
adapter = AnthropicClaudeAgentAdapter(ctx)
client = adapter.wrap_client(anthropic.Anthropic())

# `client` is a transparent proxy. Use it like the real client; messages.create
# / messages.stream calls emit TraceEvents into the adapter buffer.
client.messages.create(
    model="claude-3-5-sonnet-latest",
    max_tokens=512,
    messages=[{"role": "user", "content": "hello"}],
)
trace_events = adapter.flush()
```

## Identity propagation

Every emitted `TraceEvent` carries:

- `session_id` from `AdapterContext.session_id`
- `principal_id` from `AdapterContext.principal_id`
- `auth_scope` from `AdapterContext.auth_scope`
- `tenant_id` from `AdapterContext.tenant_id` (optional)
- `provenance_tag` locked per emit helper (`user_turn`, `agent_output`,
  `tool_call`, `tool_return`, `system_prompt`, `retrieved_context`, ...)

Adapters never read environment variables or contextvars for identity —
the context is the single source of truth, snapshotted at adapter
construction. This is what lets traces be re-emitted from replay
adapters without leaking the live evaluator's identity.

## Schema-extension namespace

Framework-specific metadata that does not fit the standard
`TraceEvent` schema goes under the `safety_engineer.<vendor>.*`
extension namespace (validated by `core.is_valid_extension_key`). Each
adapter declares the keys it emits; for example
`AnthropicClaudeAgentAdapter` emits
`safety_engineer.anthropic.message_id`,
`safety_engineer.anthropic.model`,
`safety_engineer.anthropic.stop_reason`, and
`safety_engineer.anthropic.cache_control_seen`.

See [`docs/superpowers/specs/2026-05-14-schema-extension-policy.md`](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/2026-05-14-schema-extension-policy.md)
for the full extension-key policy.

## API summary

| Symbol | Kind | Extra |
|---|---|---|
| `TextAdapterBase` | base class | none |
| `LangChainAdapter` | concrete adapter | `langchain` |
| `OpenAIAgentsAdapter` | concrete adapter | `openai-agents` |
| `AnthropicClaudeAgentAdapter` | concrete adapter | `anthropic` |

Concrete adapters are re-exported lazily via `__getattr__`: importing
`TextAdapterBase` works without any framework extra installed; an
`ImportError` for a missing extra surfaces only when a caller actually
references the framework-specific class.

## License

Apache 2.0 — see [`LICENSE`](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-text/LICENSE).

Contributions require [DCO](https://developercertificate.org) sign-off:
commit with `git commit -s`.