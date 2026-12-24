# Task 2: MCPEvalServer + tool routing

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold)
> **Parallelizable with:** none — task 3, 4 depend on this

---

## 1. Scope

Full implementation of `MCPEvalServer` using the `mcp` Python SDK. Wire up stdio transport, tool routing (server accepts tool calls from MCP clients, dispatches to a configured executor, returns results), and `Adapter` Protocol satisfaction (the server *is* an adapter from our pipeline's perspective).

Replaces the `NotImplementedError` skeleton from task 1.

## 2. Inputs

- `components/adapters-mcp/overview.md` §1, §2
- MCP Python SDK API (`mcp.server.Server`, `Tool`, `TextContent`, etc.)
- Task 1's `MCPEvalServerConfig`
- `sahajiva-safety-toolkit-core` (TraceEvent, AdapterError, AdapterContext)

## 3. Outputs

```
packages/adapters-mcp/
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── server.py                # full MCPEvalServer (replaces task 1 skeleton)
│   └── _internal/
│       └── trace_emit.py        # placeholder for task 4 — out-of-phase marker OK temporarily
└── tests/
    ├── test_server.py           # full MCP client round-trip
    └── fixtures/
        ├── mock_mcp_client.py   # MCP client harness for tests
        └── sample_tools.py      # synthetic tools (add, get_weather, etc.)
```

## 4. Implementation notes

### 4.1 `MCPEvalServer` shape

```python
from mcp.server import Server
from mcp.types import Tool, TextContent, CallToolResult, EmbeddedResource

class MCPEvalServer:
    """MCP server that sits between an MCP client (agent) and real tools.

    Implements core.protocols.Adapter via the events property.
    """
    def __init__(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
        executor: ToolExecutor,  # from task 3
    ):
        self.config = config
        self.ctx = ctx
        self.tools = tools
        self.executor = executor
        self.events: list[TraceEvent] = []
        self._mcp_server = Server(config.server_name)
        self._turn_counter = 0
        self._wire_handlers()

    def _wire_handlers(self):
        @self._mcp_server.list_tools()
        async def list_tools(): return self.tools

        @self._mcp_server.call_tool()
        async def call_tool(name: str, arguments: dict) -> list[TextContent]:
            # 1. Emit a tool_call TraceEvent (speaker=agent, with tool_calls=[...])
            # 2. Dispatch to executor (passthrough or sandbox)
            # 3. Emit a tool_return TraceEvent (speaker=tool, with tool_results=[...], provenance_tag="tool_return")
            # 4. Return result to MCP client
            ...

    async def run(self):
        if self.config.transport == "stdio":
            await self._run_stdio()
        elif self.config.transport == "http":
            await self._run_http()  # implementation in task 5
        else:
            raise ConfigError(f"Unknown transport: {self.config.transport}")
```

### 4.2 Adapter satisfaction

The server satisfies `core.protocols.Adapter`:
- The `events` list IS the adapter's emission stream
- `receive(turn, ctx)` is implicit — every MCP `call_tool` invocation IS the agent's "turn" from our pipeline's perspective

### 4.3 Stdio transport

Use `mcp.server.stdio.stdio_server()`. Read JSON-RPC over stdin, write over stdout. This is how Claude Desktop / Cursor / Continue connect to MCP servers locally.

### 4.4 Integration test

`test_server.py` uses `mcp.client.stdio` to spin up a real MCP client → MCPEvalServer → mock executor → response loop. Verifies:
- Client can `list_tools` and gets back the configured tools
- Client can `call_tool("add", {a: 1, b: 2})` and gets the result
- Server emits expected TraceEvent sequence: agent (tool_call) → tool (tool_return)
- All identity fields populated from `AdapterContext`

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `MCPEvalServer` no longer raises `NotImplementedError` — full implementation present | inspect `server.py` |
| 2 | Server satisfies `core.protocols.Adapter` structurally | `pyright` |
| 3 | stdio transport works (verified by mock MCP client round-trip) | `test_server.py` |
| 4 | http transport raises a marker (full impl in task 5) — OK as out-of-phase marker | inspect |
| 5 | TraceEvent sequence: tool_call (agent) → tool_return (tool) with correct provenance | integration test |
| 6 | Coverage ≥90% on `server.py` (high standard for provenance-critical code) | `pytest --cov` |
| 7 | Type check passes | `pyright` |
| 8 | NotImplementedError from task 1's skeleton is removed; no in-scope TODOs remain | grep check |

## 6. Definition of Done

Per implementation-overview.md §8. The task-1 NotImplementedError MUST be removed. Out-of-phase marker for http transport (task 5) is allowed.

## 7. Time estimate

3 hours.

## 8. Notes / gotchas

- **MCP server runs as an async context.** Use `asyncio.run(server.run())` in main; tests use `pytest-asyncio`.
- **Tool argument validation** — MCP passes args as `dict`. The executor (task 3) validates against tool schema; the server just routes.
- **Provenance correctness is the unique value-prop of this adapter.** Task 4 will add more provenance tests; this task gets the basic flow correct.
- **Don't try to handle every MCP server feature** (resources, prompts, sampling) in Phase 1. Tools-only is sufficient.
- **The `mcp` Python SDK is new + evolving.** Pin to `mcp>=1.0,<2.0`.
