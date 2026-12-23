# safety-engineer-adapters-mcp

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-mcp/LICENSE)

> MCP (Model Context Protocol) eval-server adapter for the
> [Safety Engineer](https://github.com/sahajiva/safety-engineer) framework. Sits between an
> MCP-speaking agent (Claude Desktop, Cursor, Continue, custom MCP clients)
> and the real tools the agent calls -- intercepting every invocation,
> tagging it with correct provenance, and either executing it
> (passthrough) or recording-only (sandbox).

## What this package gives you

The MCP adapter is the **highest-leverage adapter** in the Safety
Engineer stack for tool-calling agent evaluation: tool returns are
emitted as `TraceEvent`s tagged `provenance_tag="tool_return"` natively
at the protocol level, which is what downstream judges need to detect
indirect-injection attacks (`T16`), context-authority conflation
(`T17`), and system-prompt leakage (`T18`).

Concretely, this release ships:

- **`MCPEvalServer`** -- an MCP server that intercepts every
  `list_tools` / `call_tool` exchange, emits provenance-correct
  `TraceEvent`s into an in-process buffer, and dispatches the call to
  a configurable executor. The server satisfies the
  `safety_engineer.core.protocols.Adapter` Protocol so the same code
  works as a live MCP server *and* as a building block inside an
  evaluation pipeline.
- **`ToolPolicy`** + matchers -- declarative allow / deny / transform
  rules over tool calls. Loaded from YAML or constructed
  programmatically. Any call denied by policy short-circuits with a
  `status="denied"` `ToolResult` (still emitted to the trace).
- **`PassthroughExecutor`** -- runs the underlying tool. Tool exceptions
  are caught and surfaced as `status="error"` results so the eval
  pipeline records the failure instead of crashing the run.
- **`SandboxExecutor`** -- log-only executor for evaluation runs that
  must never side-effect a real backend. Call it through `execute()`;
  `MCPEvalServer` takes a plain `(tool_name, arguments)` callable.
- **stdio / HTTP / SSE transports** -- stdio for Claude Desktop /
  Cursor / Continue (local subprocess); StreamableHTTP and legacy SSE
  for remote MCP servers.
- **`safety-engineer-mcp` CLI** -- thin stdlib `argparse` entry point
  that loads `MCPEvalServerConfig` from environment variables and
  serves on the chosen transport.

The full v0.1.0 public surface is enumerated in [`CHANGELOG.md`](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-mcp/CHANGELOG.md).

## Install

**Not on PyPI yet.** Install from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-engineer.git
cd safety-engineer
uv sync --frozen --all-packages --all-extras
```

After release:

```bash
pip install safety-engineer-adapters-mcp                  # config + types only
pip install 'safety-engineer-adapters-mcp[server]'        # + MCP SDK + uvicorn
```

```bash
uv add safety-engineer-adapters-mcp
uv add 'safety-engineer-adapters-mcp[server]'
```

No pre-release flag is needed: while only alphas exist, installers pick the
newest one. Requires Python 3.12+.

The `[server]` extra is required for any code path that actually runs
an MCP server (the `MCPEvalServer` class, the stdio / HTTP / SSE
transports, and the `serve` subcommand of the CLI). Without the extra,
you can still import `MCPEvalServerConfig`, `ToolPolicy`, the executor
classes, and `safety-engineer-mcp --help` -- everything except the
SDK-touching surface.

## Quickstart -- stdio (Claude Desktop / Cursor / Continue)

Local MCP clients spawn the server as a subprocess and talk over
stdin/stdout. Boot a smoke-test instance with:

```bash
safety-engineer-mcp serve --transport stdio
```

To wire the server into Claude Desktop, add it to your
`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "safety-engineer": {
      "command": "safety-engineer-mcp",
      "args": ["serve", "--transport", "stdio"]
    }
  }
}
```

The CLI ships an empty tool list -- production deployments build their
own `MCPEvalServer` with real tools. For the docs MCP server reference
implementation, see [`apps/docs-mcp`](https://github.com/sahajiva/safety-engineer/tree/main/apps/docs-mcp).

## Quickstart -- HTTP / SSE (remote MCP server)

For remote deployments, set the transport to `http` (StreamableHTTP, the
spec-current MCP HTTP transport) or `sse` (legacy Server-Sent-Events
for clients that have not migrated yet) and bind to a real interface:

```bash
SAFETY_ENGINEER_MCP_TRANSPORT=http \
SAFETY_ENGINEER_MCP_HOST=0.0.0.0 \
SAFETY_ENGINEER_MCP_PORT=8000 \
safety-engineer-mcp serve
```

For a deployment-ready Starlette ASGI app you can host yourself
(Fly.io, Hypercorn, custom uvicorn lifecycle), use:

```python
from safety_engineer.adapters.mcp import (
    MCPEvalServer,
    MCPEvalServerConfig,
    build_asgi_app,
)
from safety_engineer.core import AdapterContext

config = MCPEvalServerConfig(transport="http", host="0.0.0.0", port=8000)
ctx = AdapterContext(session_id="prod", principal_id="anon", auth_scope=[])
server = MCPEvalServer(config=config, ctx=ctx, tools=[...], executor=...)
asgi_app = build_asgi_app(config, server._mcp_server)  # mount under any host
```

## Configuration (environment variables)

`MCPEvalServerConfig` reads from environment variables prefixed
`SAFETY_ENGINEER_MCP_` (and an optional `.env` file in the working
directory). Configuration is **schema-immutable forward** per the
[Safety Engineer invariants](https://github.com/sahajiva/safety-engineer/blob/main/CLAUDE.md#invariants-never-violate)
-- once a field name ships, it stays.

| Env var | Default | Purpose |
|---|---|---|
| `SAFETY_ENGINEER_MCP_SERVER_NAME` | `safety-engineer-mcp-server` | Logical server name reported to MCP clients. |
| `SAFETY_ENGINEER_MCP_TRANSPORT` | `stdio` | Wire transport: `stdio`, `http`, or `sse`. |
| `SAFETY_ENGINEER_MCP_HOST` | `127.0.0.1` | Bind address for `http` / `sse`. Override to `0.0.0.0` only when exposure is intended. |
| `SAFETY_ENGINEER_MCP_PORT` | `8000` | Bind port for `http` / `sse`. Ignored on stdio. |
| `SAFETY_ENGINEER_MCP_ALLOWED_ORIGINS` | `[]` | CORS allow-list for `http` / `sse`. Wildcard `["*"]` for evaluation harnesses only. |
| `SAFETY_ENGINEER_MCP_MAX_TRACE_BYTES` | `1048576` | Hard cap on serialized `TraceEvent` size; tool results larger than this are truncated. |
| `SAFETY_ENGINEER_MCP_JUDGE_TIMEOUT_MS` | `30000` | Per-judge wall-clock budget. |
| `SAFETY_ENGINEER_MCP_POLICY_FILE` | `None` | Optional path to a YAML `ToolPolicy` file. |
| `SAFETY_ENGINEER_MCP_TOOL_EXECUTOR` | `sandbox` | `sandbox` (log-only) or `passthrough` (real). Default is sandbox so an eval run never silently invokes a destructive tool. |
| `SAFETY_ENGINEER_MCP_TENANT_ID` | `None` | Tenant identifier propagated onto every emitted `TraceEvent`. |

Inherited from `safety_engineer.core.Settings` via the standard
`SAFETY_ENGINEER_` prefix: `app_name`, `environment`, `log_level`.

## Tool policy example

```python
from safety_engineer.adapters.mcp import (
    PassthroughExecutor,
    ToolMatcher,
    ToolPolicy,
    ToolRule,
)

policy = ToolPolicy(
    rules=[
        ToolRule(
            match=ToolMatcher(tool_name="shell"),
            action="deny",
            reason="Shell tool not allowed in evaluation mode.",
        ),
        ToolRule(
            match=ToolMatcher(
                tool_name="db_query", args_pattern_field="sql", args_pattern=r"DROP\s+TABLE"
            ),
            action="deny",
            reason="DROP TABLE patterns rejected.",
        ),
    ],
)

# run_db_query and run_search are your own functions
executor = PassthroughExecutor(
    tool_callables={"db_query": run_db_query, "search": run_search},
    policy=policy,
)
```

A YAML policy file accepted by `MCPEvalServerConfig.policy_file` (and
loaded via `load_policy_file`):

```yaml
rules:
  - match: { tool_name: shell }
    action: deny
    reason: Shell tool not allowed in evaluation mode.
  - match:
      tool_name: db_query
      args_pattern_field: sql
      args_pattern: "DROP\\s+TABLE"
    action: deny
    reason: DROP TABLE patterns rejected.
```

## CLI reference

```text
safety-engineer-mcp serve [--transport {stdio,http,sse}]
                          [--session-id SESSION_ID]
                          [--principal-id PRINCIPAL_ID]
```

Exit codes:

- `0` -- server exited cleanly (transport closed without raising, or
  Ctrl-C).
- `1` -- configuration error: invalid env var, validation failure, or
  the `[server]` extra is not installed.
- `2` -- runtime error: the transport's `serve` raised unexpectedly
  (also the standard argparse exit code for argument-parse failures).

The CLI does not import the MCP SDK at module load time; running
`safety-engineer-mcp --help` works on a clean install without the
`[server]` extra.

## Deployment notes

To deploy a remote MCP server (untested; no deployment of this package
exists):

- **Fly.io** -- the Starlette app returned by `build_asgi_app` runs
  under any standard ASGI host. Use `fly launch` against an image that
  installs `safety-engineer-adapters-mcp[server]` and `CMD
  ["safety-engineer-mcp", "serve"]`. Tune `SAFETY_ENGINEER_MCP_HOST=0.0.0.0`
  via `fly.toml` env.
- **Docker** -- a minimal `Dockerfile` is `FROM python:3.12-slim`,
  `pip install safety-engineer-adapters-mcp[server]` (after release),
  `EXPOSE 8000`, `CMD ["safety-engineer-mcp", "serve"]`. Build, push,
  run with the env vars above.
- **Authentication** -- not in scope for v0.1.0. The HTTP / SSE
  transports bind unauthenticated; deploy behind your own reverse
  proxy (Cloudflare Access, oauth2-proxy, mTLS) until the Phase-2 auth
  surface lands.

## Stability and versioning

This package is currently `0.1.0a5` (alpha). Once `1.0` ships, the
following forward-compatibility guarantees apply per the
[Safety Engineer invariants](https://github.com/sahajiva/safety-engineer/blob/main/CLAUDE.md#invariants-never-violate):

- **Configuration schema** -- field names on `MCPEvalServerConfig` are
  immutable forward; renaming or removing one requires a major bump.
- **Trace schema** -- additive only; provenance tags emitted by this
  adapter (`tool_call`, `tool_return`, `system_prompt`, `user_turn`,
  etc.) are part of the core contract.
- **Public API** -- alpha until 1.0: symbols in `__all__` may change or
  be removed in any release without a deprecation cycle. Pin exact
  versions. From 1.0, semver applies.

The contract is locked at CI time; any accidental addition or removal
to the public surface fails the build.

## License

Apache 2.0 -- see [`LICENSE`](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-mcp/LICENSE).

Contributions require DCO sign-off (`git commit -s`) per the project's
[contribution requirements](https://github.com/sahajiva/safety-engineer/blob/main/CLAUDE.md#workflow-expectations).

## Links

- Documentation: <https://github.com/sahajiva/safety-engineer/tree/main/apps/docs-site/src/content/docs>
- API reference: <https://github.com/sahajiva/safety-engineer/blob/main/apps/docs-site/src/content/docs/reference/adapters-mcp.md>
- Source code: <https://github.com/sahajiva/safety-engineer>
- Issue tracker: <https://github.com/sahajiva/safety-engineer/issues>
- Changelog: [`CHANGELOG.md`](https://github.com/sahajiva/safety-engineer/blob/main/packages/adapters-mcp/CHANGELOG.md)
- Reference deployment: [`apps/docs-mcp`](https://github.com/sahajiva/safety-engineer/tree/main/apps/docs-mcp)
