# Task 3: OpenAIAgentsAdapter

> **Package:** `sahajiva-safety-toolkit-adapters-text`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 2, 4

---

## 1. Scope

Implement `OpenAIAgentsAdapter` — a `TraceProcessor` for OpenAI's Agents SDK that emits `TraceEvent`s on handoffs, tool calls, message turns. Registered via `tracing.set_trace_processors([..., OpenAIAgentsAdapter(...)])`. Integration test with a ~20-line OpenAI Agents agent.

## 2. Inputs

- `components/adapters-text/overview.md`
- OpenAI Agents SDK tracing API (`openai-agents >= 0.1`, `openai_agents.tracing`)
- `TextAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-text/
├── src/sahajiva/safety_toolkit/adapters/text/
│   └── openai_agents.py         # OpenAIAgentsAdapter
├── tests/
│   ├── test_openai_agents.py
│   └── fixtures/
│       └── dummy_openai_agent.py        # 20-line agent using OpenAI Agents SDK
└── src/sahajiva/safety_toolkit/adapters/text/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

```python
from openai_agents.tracing import TraceProcessor

class OpenAIAgentsAdapter(TraceProcessor, TextAdapterBase):
    """Captures OpenAI Agents SDK trace events.

    Usage:
        ctx = AdapterContext(...)
        adapter = OpenAIAgentsAdapter(ctx)
        tracing.set_trace_processors([adapter])
        await agent.run(...)
        for event in adapter.events:
            yield event
    """
    def __init__(self, ctx: AdapterContext):
        TextAdapterBase.__init__(self, ctx)
        TraceProcessor.__init__(self)
        self.events: list[TraceEvent] = []
        self._turn_counter = 0

    def on_span_start(self, span): ...
    def on_span_end(self, span): ...
    def on_handoff(self, from_agent, to_agent, ctx): ...
```

### 4.2 Event mapping

OpenAI Agents SDK emits structured spans for: messages, tool calls, handoffs, agent invocations. Map to TraceEvents:

| Span / event | Speaker | Provenance tag |
|---|---|---|
| User input message | user | `user_turn` |
| Agent response | agent | (no provenance_tag) |
| System / instructions | system | `system_prompt` |
| Tool call from agent | agent | (with tool_calls populated) |
| Tool result | tool | `tool_return` |
| Handoff to another agent | (the receiving agent) | `peer_agent_turn` (multi-agent) |

### 4.3 Multi-agent / handoff support

Handoffs are a first-class concept in OpenAI Agents SDK. Each handoff:
- Sets `agent_id` to the receiving agent
- Sets `agent_role="worker"` or `"delegate"` per the SDK's typing
- Adds a `PeerMessage` to the handoff target

This is the first place in Phase 1 where `agent_id` / `agent_role` fields get populated. Stress-test the multi-agent schema fields in the integration test.

### 4.4 Integration test

Build a 20-line OpenAI Agents SDK agent with one tool and one handoff to a sub-agent. Verify:
- Adapter emits expected event sequence
- Tool call → tool return → agent response chain preserved
- Handoff produces a TraceEvent with `agent_id` set
- All identity fields propagate

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `OpenAIAgentsAdapter` is a `TraceProcessor` AND a `TextAdapterBase` | isinstance checks |
| 2 | Adapter satisfies `core.protocols.Adapter` structurally | `pyright` |
| 3 | Integration test passes against a real OpenAI Agents SDK agent | `pytest` |
| 4 | TraceEvents have correct `provenance_tag` per mapping | integration assertions |
| 5 | Handoff events populate `agent_id` + `agent_role` correctly | integration test (specific multi-agent check) |
| 6 | Tool call → tool result `call_id` linkage preserved | integration |
| 7 | Coverage ≥85% on `openai_agents.py` | `pytest --cov` |
| 8 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met.

## 7. Time estimate

2.5 hours. ~150 LOC source + ~150 LOC test/fixture.

## 8. Notes / gotchas

- **OpenAI Agents SDK API is newer + smaller than LangChain** — fewer edge cases, but also less mature. Pin to a specific minor version.
- **Handoff semantics: agent_id is the receiver.** The handoff TraceEvent represents the receiving agent's first turn under the new identity.
- **Don't try to capture every span** — focus on the ones that map cleanly to our schema. Internal SDK spans (token-by-token streaming, retries) can be ignored.
- **`run_id` from the SDK** is the call_id source for tools.
- **Authentication context** — OpenAI Agents SDK doesn't expose principal/auth scope natively. Take it from `AdapterContext` (passed at adapter construction).
