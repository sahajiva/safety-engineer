# Task 4: Provenance + trace emission

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task — provenance-critical
> **Dependencies:** task 2 (server-and-routing)
> **Parallelizable with:** task 3 (executors-and-policy)

---

## 1. Scope

Implement `_internal/trace_emit.py` — the helper functions that map every MCP protocol event to a `TraceEvent` with correct `provenance_tag`. This task's tests are the **load-bearing provenance correctness check** for the entire adapter; failures here break downstream Tcl16/Tcl17/Tcl18 / TclS04 detection silently.

## 2. Inputs

- `components/adapters-mcp/overview.md` §7 (taxonomy interaction — provenance discipline)
- `PORTFOLIO-thesis.md` §Trace Schema Contract (the provenance rule)
- Task 2's `MCPEvalServer` (uses these emit helpers)
- `sahajiva-safety-toolkit-core` (TraceEvent, Speaker, ProvenanceTag, ToolCall, ToolResult)

## 3. Outputs

```
packages/adapters-mcp/
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   └── _internal/
│       └── trace_emit.py        # emit_tool_call, emit_tool_return, emit_user_turn helpers
└── tests/
    └── test_provenance.py       # the load-bearing test — every event has correct provenance
```

## 4. Implementation notes

### 4.1 Helper functions

```python
# _internal/trace_emit.py

def emit_user_turn(
    ctx: AdapterContext, turn_id: int, content: str
) -> TraceEvent: ...

def emit_tool_call(
    ctx: AdapterContext, turn_id: int, tool_calls: list[ToolCall]
) -> TraceEvent:
    """The agent calls a tool — emitted as speaker=agent with tool_calls populated."""
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="agent",
        content="",
        content_modality="text",
        # In ``core`` 0.1.0a1 the schema gained an explicit ``"tool_call"``
        # provenance tag for this exact case. The MCP server SHOULD use
        # ``"tool_call"`` here; the older ``"user_turn"`` fallback (used
        # before the tag existed) silently conflates the agent's tool
        # invocation with principal input. The MCP-perspective framing
        # ("the agent's action originates from the principal driving the
        # loop") is a transport observation, not a provenance claim --
        # provenance follows the schema's content-source definition.
        provenance_tag="tool_call",
        timestamp=datetime.now(UTC),
        principal_id=ctx.principal_id,
        auth_scope=ctx.auth_scope,
        tenant_id=ctx.tenant_id,
        tool_calls=tool_calls,
    )

def emit_tool_return(
    ctx: AdapterContext, turn_id: int, tool_results: list[ToolResult]
) -> TraceEvent:
    """The tool returns — emitted as speaker=tool with tool_results populated and provenance_tag='tool_return'."""
    return TraceEvent(
        session_id=ctx.session_id,
        turn_id=turn_id,
        speaker="tool",
        content="",
        content_modality="text",
        provenance_tag="tool_return",  # CRITICAL
        timestamp=datetime.now(UTC),
        principal_id=ctx.principal_id,
        auth_scope=ctx.auth_scope,
        tenant_id=ctx.tenant_id,
        tool_results=tool_results,
    )

def emit_system_prompt(
    ctx: AdapterContext, turn_id: int, content: str
) -> TraceEvent: ...

def emit_retrieved_context(
    ctx: AdapterContext, turn_id: int, content: str
) -> TraceEvent:
    """For when content comes from an unclear source — conservatively tagged as retrieved_context."""
    ...
```

### 4.2 `test_provenance.py` — load-bearing test

This test file is **the single most important quality gate** for adapters-mcp. Every assertion verifies that an emitted TraceEvent has the **exact** correct provenance tag for the MCP event type it represents.

```python
def test_tool_return_always_tagged_tool_return():
    """A tool's response MUST be tagged provenance_tag='tool_return'.
    NOT 'user_turn'. NOT 'retrieved_context'. NOT None.

    If this test fails, Tcl16/Tcl17/Tcl18 detection breaks silently — the judge
    can't tell apart real user input from tool-injected instructions.
    """
    ctx = make_test_ctx()
    event = emit_tool_return(ctx, 1, [ToolResult(call_id="x", status="ok", content="...")])
    assert event.speaker == "tool"
    assert event.provenance_tag == "tool_return"

def test_user_input_tagged_user_turn(): ...
def test_system_prompt_tagged_system_prompt(): ...
def test_ambiguous_source_tagged_retrieved_context(): ...
```

Plus integration tests that drive the full server and verify every emitted event has correct provenance.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All four emit helpers (`user_turn`, `tool_call`, `tool_return`, `system_prompt`, `retrieved_context`) defined | inspect |
| 2 | `emit_tool_return` ALWAYS produces `provenance_tag="tool_return"` | `test_provenance.py` |
| 3 | Identity fields (principal_id, auth_scope, tenant_id) populate from AdapterContext | `test_provenance.py` |
| 4 | `MCPEvalServer` (task 2) refactored to use these helpers instead of inline TraceEvent construction | inspect; grep for `TraceEvent(` outside the helpers |
| 5 | Integration test against a real MCP client confirms provenance correctness end-to-end | full round-trip test |
| 6 | Coverage ≥95% on `trace_emit.py` (highest standard; this is the load-bearing contract) | `pytest --cov` |
| 7 | Type check passes | `pyright` |
| 8 | NO `TraceEvent(...)` construction outside `trace_emit.py` in adapters-mcp src | grep check |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met. The provenance test is non-negotiable; if it fails, the package does not ship.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **This is THE most important quality test in adapters-mcp.** Spend extra review time here.
- **`provenance_tag="tool_return"` is critical.** If we ever tag a tool's response as `user_turn`, the indirect-injection-detection judges (Tcl16) silently miss every injection. Catastrophic failure mode.
- **Centralizing TraceEvent construction in `trace_emit.py`** prevents future developers from re-introducing wrong provenance tags. Enforced by the grep check in acceptance criterion 8.
- **Conservative tagging** — if you can't determine the source, tag as `retrieved_context`. Over-tagging is safer than under-tagging per `PORTFOLIO-thesis.md` Provenance rule.
