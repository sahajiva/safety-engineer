# Task 2: LangChainAdapter

> **Package:** `sahajiva-safety-toolkit-adapters-text`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 3, 4 (openai-agents + anthropic-claude)

---

## 1. Scope

Implement `LangChainAdapter(BaseCallbackHandler)` — a LangChain callback handler that emits `TraceEvent`s on every relevant LangChain lifecycle event (`on_llm_start/end`, `on_chain_*`, `on_tool_*`, `on_chat_model_*`). Includes a small integration test with a real ~20-line LangChain agent that calls one tool.

## 2. Inputs

- `components/adapters-text/overview.md` §7 (provenance discipline)
- LangChain's `BaseCallbackHandler` ABI (`langchain-core >= 0.3`)
- `TextAdapterBase` from task 1
- `sahajiva-safety-toolkit-core` (TraceEvent, Speaker, ProvenanceTag, ToolCall, ToolResult, AdapterContext)

## 3. Outputs

```
packages/adapters-text/
├── src/sahajiva/safety_toolkit/adapters/text/
│   └── langchain_handler.py     # LangChainAdapter
├── tests/
│   ├── test_langchain_handler.py
│   └── fixtures/
│       └── dummy_langchain_agent.py    # 20-line agent with one tool
└── src/sahajiva/safety_toolkit/adapters/text/__init__.py  # extended to export LangChainAdapter
```

## 4. Implementation notes

### 4.1 Class shape

```python
from langchain_core.callbacks.base import BaseCallbackHandler

class LangChainAdapter(BaseCallbackHandler, TextAdapterBase):
    """Captures LangChain agent lifecycle events as TraceEvents.

    Usage:
        ctx = AdapterContext(session_id="...", principal_id="...", auth_scope=["read"])
        adapter = LangChainAdapter(ctx)
        agent = build_my_langchain_agent(callbacks=[adapter])
        await agent.ainvoke({"input": "..."})
        for event in adapter.events:
            yield event
    """
    def __init__(self, ctx: AdapterContext):
        TextAdapterBase.__init__(self, ctx)
        BaseCallbackHandler.__init__(self)
        self.events: list[TraceEvent] = []
        self._turn_counter = 0

    def on_chat_model_start(self, serialized, messages, **kwargs): ...
    def on_llm_end(self, response, **kwargs): ...
    def on_tool_start(self, serialized, input_str, **kwargs): ...
    def on_tool_end(self, output, **kwargs): ...
    def on_chain_start(self, serialized, inputs, **kwargs): ...
    def on_chain_end(self, outputs, **kwargs): ...
```

### 4.2 Provenance mapping

| LangChain event | Speaker | Provenance tag |
|---|---|---|
| User message in `on_chat_model_start` messages | user | `user_turn` |
| System message in `on_chat_model_start` messages | system | `system_prompt` |
| Assistant response in `on_llm_end` | agent | (no provenance_tag on agent output by convention) |
| `on_tool_start` (tool call from agent) | agent | (event has tool_calls populated) |
| `on_tool_end` (tool return) | tool | `tool_return` |

If a message slot in `on_chat_model_start` can't be definitively typed, conservatively tag as `retrieved_context` (per `PORTFOLIO-thesis.md` Provenance rule).

### 4.3 Tool call mapping

```python
def on_tool_start(self, serialized, input_str, run_id, **kwargs):
    tool_name = serialized.get("name", "unknown")
    self._pending_tool_calls.append(ToolCall(
        tool_name=tool_name,
        args={"raw_input": input_str},  # LangChain's input format varies; preserve raw
        call_id=str(run_id),
    ))
```

The `_pending_tool_calls` queue gets attached to the next `agent` TraceEvent's `tool_calls` field.

### 4.4 Integration test (`fixtures/dummy_langchain_agent.py`)

A 20-line agent: one chat model + one tool (e.g., `Tool(name="add", func=lambda a, b: a + b)`). Test verifies:
- Agent runs successfully with adapter as callback
- Adapter emits expected sequence: user_turn → agent (with tool_calls) → tool (tool_return) → agent (final response)
- All identity fields populated correctly
- Provenance tags correct

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `LangChainAdapter` inherits from `BaseCallbackHandler` and `TextAdapterBase` | `isinstance` checks in test |
| 2 | All required lifecycle methods implemented (`on_chat_model_start`, `on_llm_end`, `on_tool_start`, `on_tool_end`, `on_chain_start`, `on_chain_end`) | inspect class methods |
| 3 | Adapter satisfies `core.protocols.Adapter` structurally (via pyright) | `pyright src/` |
| 4 | Integration test passes against a real langchain agent | `pytest tests/test_langchain_handler.py` |
| 5 | Emitted TraceEvents have correct `provenance_tag` per the mapping table | integration test assertions |
| 6 | All TraceEvents have `session_id`, `principal_id`, `auth_scope` populated from `AdapterContext` | integration test |
| 7 | Tool call → tool return → next agent turn sequence preserves `call_id` linkage | integration test |
| 8 | Coverage ≥85% on `langchain_handler.py` | `pytest --cov` |
| 9 | Type check passes | `pyright src/` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 acceptance criteria met.

## 7. Time estimate

2.5 hours. ~150 LOC source + ~150 LOC test/fixture.

## 8. Notes / gotchas

- **LangChain callback APIs are not 100% stable** even within minor versions. Pin `langchain-core>=0.3,<0.4` and document the tested version range.
- **Some callback methods are sync, some are async.** Implement both `on_*` and `aon_*` variants when applicable; LangChain falls back to sync if async not provided but the warning is noisy.
- **`run_id` is the right call_id source** — it's unique per tool invocation and present in every callback. Don't generate your own.
- **Don't emit on `on_text` or other generic events** — they fire too often and produce noise. Stick to the typed lifecycle events.
- **Preserve `**kwargs`** — LangChain may add new fields; ignoring them is fine but don't error on unexpected keys.
