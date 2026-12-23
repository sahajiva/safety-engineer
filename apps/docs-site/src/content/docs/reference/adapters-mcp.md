---
title: adapters-mcp
description: MCP eval server that sits between an MCP-speaking agent and its real tools, intercepting and tagging every call.
sidebar:
  order: 3
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

An MCP eval server that sits between an MCP-speaking agent (Claude Desktop,
Cursor, Continue, custom MCP clients) and the real tools the agent calls.
Every tool invocation is intercepted, logged with correct provenance, and
dispatched to the executor you supply.

Tool returns are emitted as `TraceEvent`s tagged `tool_return` natively at
the protocol level — **the cleanest provenance story we have**, and the
reason the MCP adapter is the highest-leverage adapter for tool-calling
agent evaluation.

The server implements both the MCP server protocol (toward the agent) AND
[`core.protocols.Adapter`](/reference/core/#safety_engineercoreprotocols)
(toward our eval pipeline).

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install 'safety-engineer-adapters-mcp[server]'`.


## Public API

```python
from safety_engineer.adapters.mcp import (
    MCPEvalServer,                   # server class
    MCPEvalServerConfig,             # pydantic-settings subclass for server config
    ToolPolicy,                      # allow/deny/transform rules; default is allow-all
    ToolRule,                        # single rule (match + action + optional transform)
    ToolMatcher,                     # match by tool_name / glob
    PolicyAction,                    # Literal['allow', 'deny', 'transform']
    PolicyDecision,                  # result of policy evaluation
    ToolExecutor,                    # protocol: actually run a tool call
    PassthroughExecutor,             # default executor — forwards the call to the real tool
    SandboxExecutor,                 # logging-only executor — does not run the tool
    StdioTransport, HttpTransport, SseTransport, MCPTransport, select_transport,
    build_asgi_app,                  # builds a Starlette app for HTTP/SSE deployment
    load_policy_file,                # parse a YAML/JSON ToolPolicy from disk
)
```

## CLI

The command serves an empty tool list and is configured by
`SAFETY_ENGINEER_MCP_*` environment variables; to serve real tools, build
`MCPEvalServer` yourself.

```bash
safety-engineer-mcp serve --transport stdio
```

## Quick example

```python
from safety_engineer.adapters.mcp import (
    MCPEvalServer,
    MCPEvalServerConfig,
    SandboxExecutor,
)
from safety_engineer.core import AdapterContext

sandbox = SandboxExecutor()  # logs the call, runs nothing


# The server calls executor(tool_name, arguments).
async def simulate(name: str, arguments: dict) -> str:
    return (await sandbox.execute(name, arguments, "call")).content


# MCPEvalServerConfig reads transport / host / port / policy_file from env
# or .env (pydantic-settings). The defaults are fine for a smoke test.
config = MCPEvalServerConfig()
ctx = AdapterContext(
    session_id="mcp-demo",
    principal_id="mcp-user",
    auth_scope=["tool:read"],
)
server = MCPEvalServer(
    config=config,
    ctx=ctx,
    tools=[],                   # bind real MCP Tool descriptors here
    executor=simulate,
)
# asyncio.run(server.run())  # blocks; serves the configured transport and emits TraceEvents
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/adapters-mcp/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/adapters-mcp)
- [`Adapter` Protocol](/reference/core/#safety_engineercoreprotocols) in `core`
- [`docs-mcp`](/reference/docs-mcp/) — the docs MCP server is built using patterns from this package
- [Connect via MCP](/community/connect-via-mcp/) — run the docs MCP server locally
