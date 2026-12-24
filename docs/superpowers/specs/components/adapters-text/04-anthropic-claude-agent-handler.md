# Task 4: AnthropicClaudeAgentAdapter

> **Package:** `sahajiva-safety-toolkit-adapters-text`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** tasks 2, 3

---

## 1. Scope

Implement `AnthropicClaudeAgentAdapter` — wraps Anthropic's Claude Agent SDK (`ClaudeSDKClient` / `AsyncClient.messages.stream`) and emits `TraceEvent`s. Integration test with a 20-line Claude Agent SDK agent.

## 2. Inputs

- `components/adapters-text/overview.md`
- Anthropic Python SDK + Claude Agent SDK API (`anthropic >= 0.40`)
- `TextAdapterBase` from task 1
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-text/
├── src/sahajiva/safety_toolkit/adapters/text/
│   └── anthropic_claude_agent.py        # AnthropicClaudeAgentAdapter
├── tests/
│   ├── test_anthropic_claude_agent.py
│   └── fixtures/
│       └── dummy_anthropic_agent.py     # 20-line agent
└── src/sahajiva/safety_toolkit/adapters/text/__init__.py  # extended
```

## 4. Implementation notes

### 4.1 Class shape

The Claude Agent SDK is structured around `ClaudeSDKClient` (sync) and `AsyncClient` (async). Both expose `messages.stream(...)` and `messages.create(...)`. The adapter wraps these:

```python
class AnthropicClaudeAgentAdapter(TextAdapterBase):
    """Captures Anthropic Claude Agent SDK interactions as TraceEvents.

    Usage:
        ctx = AdapterContext(...)
        adapter = AnthropicClaudeAgentAdapter(ctx)
        wrapped_client = adapter.wrap_client(client)  # client is ClaudeSDKClient
        result = wrapped_client.messages.create(...)
        for event in adapter.events:
            yield event
    """
    def __init__(self, ctx: AdapterContext):
        super().__init__(ctx)
        self.events: list[TraceEvent] = []
        self._turn_counter = 0

    def wrap_client(self, client) -> Any:
        """Returns a transparent proxy around the client that captures events."""
        ...

    def _on_message_create(self, request, response): ...
    def _on_message_stream_chunk(self, chunk): ...
    def _on_tool_use(self, tool_use_block): ...
```

### 4.2 Event mapping

| Claude Agent event | Speaker | Provenance tag |
|---|---|---|
| User message in `messages` input | user | `user_turn` |
| System parameter | system | `system_prompt` |
| Assistant response content blocks | agent | (no provenance_tag; tool_use blocks add tool_calls) |
| `tool_use` block in assistant response | agent | (tool_calls populated; one TraceEvent for the assistant turn) |
| `tool_result` content block in next user message | tool | `tool_return` |
| `cache_control` segments | (same as wrapping content; cache_control is meta) | preserve in `_extra` |

### 4.3 Streaming variant

`messages.stream(...)` produces delta events. For Phase 1, accumulate the stream and emit one complete TraceEvent at stream end (per `tech-stack.md` §4.1 — streaming judge mode is Phase 2). Optionally tag the final event with `stream_id` for forward compat.

### 4.4 Integration test

Build a 20-line agent using `ClaudeSDKClient.messages.create(...)` with one tool definition (e.g., a weather tool). Test verifies:
- Adapter wraps the client successfully
- Calling messages.create produces the expected TraceEvent sequence
- tool_use → tool_result chain captures correctly
- Identity fields propagate

CI can use a recorded fixture (VCR-style) to avoid hitting the Anthropic API. Live mode is opt-in via `-m e2e`.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `AnthropicClaudeAgentAdapter` extends `TextAdapterBase` | isinstance |
| 2 | `wrap_client()` returns a transparent proxy that captures events without breaking the SDK's API | integration test (basic SDK calls still work) |
| 3 | Adapter satisfies `core.protocols.Adapter` structurally | `pyright` |
| 4 | Integration test passes (with recorded fixture) | `pytest` |
| 5 | Live e2e test passes (opt-in via `-m e2e`) | `pytest -m e2e` (CI: scheduled, not per-PR) |
| 6 | TraceEvents have correct `provenance_tag` per mapping | integration assertions |
| 7 | tool_use → tool_result chain preserves call_id | integration |
| 8 | Streaming variant accumulates correctly into a complete-turn TraceEvent | streaming test |
| 9 | Coverage ≥85% on `anthropic_claude_agent.py` | `pytest --cov` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 criteria met.

## 7. Time estimate

2.5 hours. ~180 LOC source + ~200 LOC test (VCR fixture handling adds bulk).

## 8. Notes / gotchas

- **The Claude Agent SDK API surface evolves quickly.** Pin `anthropic>=0.40,<0.45` and document tested versions.
- **Don't try to capture token-level streaming events for Phase 1.** Accumulate and emit complete turns. Per `tech-stack.md` decision.
- **`tool_use` blocks are part of the assistant message** — emit one TraceEvent for the assistant turn with `tool_calls=[...]`, not separate events per tool.
- **`cache_control` segments** are Anthropic's prompt-caching mechanism. They're cache metadata, not content. Preserve them as `_extra` but don't tag them as separate provenance.
- **VCR-style fixtures** (e.g., `pytest-vcr`) are recommended to avoid hitting the live Anthropic API in CI. The first recording captures a real interaction; subsequent runs replay it.
