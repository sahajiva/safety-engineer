# Task 3: MCP server + resources + get_page tool

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task
> **Dependencies:** tasks 1 + 2 (scaffold + indexer)
> **Parallelizable with:** none

---

## 1. Scope

Full `MCPDocsServer` implementation. Exposes content as MCP resources (`docs://safety-toolkit/<path>`) + a `get_page` tool. Built on `sahajiva-safety-toolkit-adapters-mcp` primitives.

Replaces the task-1 NotImplementedError skeleton.

## 2. Inputs

- Task 1's scaffold
- Task 2's `ContentIndexer`
- `sahajiva-safety-toolkit-adapters-mcp` (MCPEvalServer for reference patterns)
- `mcp>=1.0` (`mcp.server.Server`, `Resource`, `Tool`)

## 3. Outputs

```
apps/docs-mcp/
├── src/safety_toolkit_docs_mcp/
│   └── server.py                # full MCPDocsServer
└── tests/
    └── test_server.py           # MCP client round-trip
```

## 4. Implementation notes

### 4.1 `MCPDocsServer`

```python
from mcp.server import Server
from mcp.types import Resource, TextContent, Tool

class MCPDocsServer:
    """Serves docs content via MCP protocol.

    Exposes:
    - Resources: docs://safety-toolkit/<path> for every indexed page
    - Tool: get_page(path) — convenience tool for clients that prefer tools
    - Tool: search(query, limit) — implemented in task 4
    """

    def __init__(self, config: MCPDocsServerConfig, indexer: ContentIndexer):
        self.config = config
        self.indexer = indexer
        self._mcp_server = Server(config.server_name)
        self._wire_handlers()

    def _wire_handlers(self):
        @self._mcp_server.list_resources()
        async def list_resources() -> list[Resource]:
            return [
                Resource(
                    uri=f"docs://safety-toolkit/{path}",
                    name=self.indexer.get(path).title,
                    description=self.indexer.get(path).sidebar_label or "",
                    mimeType="text/markdown",
                )
                for path in self.indexer.all_paths()
            ]

        @self._mcp_server.read_resource()
        async def read_resource(uri: str) -> str:
            path = uri.removeprefix("docs://safety-toolkit/")
            doc = self.indexer.get(path)
            if not doc:
                raise ScenarioError(f"Document not found: {path}", uri=uri)
            return doc.content

        @self._mcp_server.list_tools()
        async def list_tools() -> list[Tool]:
            return [
                Tool(
                    name="get_page",
                    description="Return the markdown content of a specific docs page",
                    inputSchema={"type": "object", "properties": {"path": {"type": "string"}}},
                ),
                # search tool added in task 4
            ]

        @self._mcp_server.call_tool()
        async def call_tool(name: str, arguments: dict) -> list[TextContent]:
            if name == "get_page":
                path = arguments["path"]
                doc = self.indexer.get(path)
                if not doc:
                    return [TextContent(type="text", text=f"Not found: {path}")]
                return [TextContent(type="text", text=doc.content)]
            # search handled in task 4
            ...

    async def run(self):
        """Start the MCP server based on configured transport."""
        if self.config.transport == "stdio":
            from mcp.server.stdio import stdio_server
            async with stdio_server() as (read, write):
                await self._mcp_server.run(read, write, ...)
        elif self.config.transport == "http":
            await self._run_http()  # implementation in task 6

    async def _run_http(self):
        # Placeholder; full implementation in task 6 (Fly deploy)
        raise NotImplementedError("HTTP transport in task 6 — se-xxxxxx")
```

### 4.2 Integration test

`test_server.py` uses `mcp.client.stdio` to spin up a real MCP client → MCPDocsServer → expected resource list / read / tool call round-trip.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `MCPDocsServer` no longer raises NotImplementedError in `__init__` | inspect |
| 2 | `list_resources` returns one Resource per indexed page | test (with fixture tree) |
| 3 | `read_resource(uri)` returns the page content | test |
| 4 | `get_page(path)` tool returns the page content | test |
| 5 | `get_page` for unknown path returns "Not found" error message (graceful) | test |
| 6 | stdio transport works end-to-end (MCP client connects, lists, reads) | test |
| 7 | HTTP transport raises NotImplementedError with task-6 marker (acceptable per DoD §8.4) | inspect |
| 8 | Coverage ≥85% on server.py | `pytest --cov` |
| 9 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met. Task-1 NotImplementedError removed; task-6 marker for HTTP transport allowed.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **Resource URI scheme** is `docs://safety-toolkit/<path>`. Lock this — it's the public contract for MCP clients.
- **MCP SDK API** uses async; tests use `pytest-asyncio`.
- **Search tool** is NOT included in this task — task 4 adds it. The `call_tool` handler is just for `get_page` for now.
