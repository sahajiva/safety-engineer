---
title: adapters-mcp
description: MCP eval server that sits between an MCP-speaking agent and its real tools, intercepting and tagging every call.
sidebar:
  order: 3
---

An MCP eval server that sits between an MCP client (Claude Desktop, Cursor,
Continue, your own) and the tools it calls. Each call is intercepted, recorded
with its provenance and passed to the executor you supply. MCP marks tool
returns itself, so they are tagged `tool_return` without guessing. The server
speaks MCP to the agent and implements the
[`Adapter`](/reference/core/#sahajivasafety_toolkitcoreprotocols) protocol toward the
evaluation pipeline. Source:
[`packages/adapters-mcp`](https://github.com/sahajiva/safety-toolkit/tree/main/packages/adapters-mcp).

## Install

```bash
pip install 'sahajiva-safety-toolkit-adapters-mcp[server]'
```

## Public API

```python
from sahajiva.safety_toolkit.adapters.mcp import (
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

The command serves an empty tool list. `SAFETY_TOOLKIT_MCP_*` environment
variables configure it. To serve real tools, build `MCPEvalServer` yourself.

```bash
safety-toolkit-mcp serve --transport stdio
```

## Quick example

```python
from sahajiva.safety_toolkit.adapters.mcp import (
    MCPEvalServer,
    MCPEvalServerConfig,
    SandboxExecutor,
)
from sahajiva.safety_toolkit.core import AdapterContext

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
