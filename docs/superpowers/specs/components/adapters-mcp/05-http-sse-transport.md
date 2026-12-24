# Task 5: HTTP/SSE transport

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (server-and-routing) + task 4 (provenance-and-emit)
> **Parallelizable with:** none

---

## 1. Scope

Add HTTP/SSE transport variant for remote MCP clients connecting to `mcp.sahajiva.org`. Wrap `MCPEvalServer` in an ASGI app suitable for deployment to Fly.io. The stdio transport from task 2 stays as-is — this task is additive.

## 2. Inputs

- `components/adapters-mcp/overview.md` §1 (HTTP/SSE for remote clients)
- MCP Python SDK HTTP/SSE transport API (`mcp.server.sse`)
- Task 2's `MCPEvalServer`
- `sahajiva-safety-toolkit-core`

## 3. Outputs

```
packages/adapters-mcp/
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── server.py                # extended to implement _run_http()
│   └── _internal/
│       └── asgi.py              # ASGI app factory for deployment
└── tests/
    └── test_http_transport.py   # HTTP/SSE round-trip test
```

## 4. Implementation notes

### 4.1 `_run_http`

Use the MCP SDK's SSE transport via Starlette/ASGI. Wrap into a deployable ASGI app:

```python
# server.py (extension)

async def _run_http(self):
    from starlette.applications import Starlette
    from starlette.routing import Route, Mount
    from mcp.server.sse import SseServerTransport

    sse_transport = SseServerTransport("/messages/")

    async def handle_sse(request):
        async with sse_transport.connect_sse(
            request.scope, request.receive, request._send
        ) as (read_stream, write_stream):
            await self._mcp_server.run(read_stream, write_stream, ...)

    app = Starlette(routes=[
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ])

    import uvicorn
    config = uvicorn.Config(app, host=self.config.http_host, port=self.config.http_port)
    await uvicorn.Server(config).serve()
```

### 4.2 ASGI app factory

```python
# _internal/asgi.py

def create_app(config: MCPEvalServerConfig, ctx: AdapterContext, tools, executor) -> Starlette:
    """Factory function for the ASGI app — useful for deployment to Fly.io,
    Cloudflare Workers (via wrappers), or any ASGI-compatible host.
    """
    server = MCPEvalServer(config, ctx, tools, executor)
    # ... build Starlette app and return
    return app
```

### 4.3 `test_http_transport.py`

Spin up the HTTP server in a test fixture; connect with the `mcp` SDK's HTTP client; verify the same round-trip as task 2's stdio test, but over HTTP.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `_run_http` implemented; the task-2 NotImplementedError marker removed | inspect `server.py` |
| 2 | `create_app(...)` returns a Starlette app suitable for ASGI deployment | inspect; tests construct the app |
| 3 | HTTP/SSE round-trip works (mock MCP client over HTTP) | `test_http_transport.py` |
| 4 | Provenance discipline preserved over HTTP (same provenance rules apply) | `test_http_transport.py` |
| 5 | Server listens on configured host:port from `MCPEvalServerConfig` | test verifies bind |
| 6 | Coverage ≥85% on HTTP transport code | `pytest --cov` |
| 7 | Type check passes | `pyright` |
| 8 | All task-2 markers removed; no in-scope TODOs remain | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **MCP HTTP/SSE transport spec is newer than stdio.** Pin to a known-working version of the `mcp` SDK and document.
- **Production deployment will be on Fly.io** (per tech-stack.md §4.4). The ASGI app factory makes this trivial — Fly accepts standard ASGI/WSGI apps.
- **Auth is NOT in scope for Phase 1.** The docs MCP server is public-read; auth comes Phase 2. Document in README.
- **CORS** — for browser-based MCP clients, CORS headers may be needed. Add as needed in `create_app`.
- **Keep stdio transport intact.** Don't replace it; HTTP/SSE is an additional transport, not a replacement.
