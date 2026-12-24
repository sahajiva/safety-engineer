# Changelog

All notable changes to `sahajiva-safety-toolkit-adapters-mcp` are documented in this
file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Once the package reaches `1.0.0`, every entry in `__all__` becomes part of the
permanent forward-compatibility contract per the
[Safety Toolkit invariants](https://github.com/sahajiva/safety-toolkit/blob/main/CLAUDE.md#invariants-never-violate):
trace-schema fields are additive only, a renamed taxonomy ID stays a permanent
alias and is never reused,
configuration field names are immutable forward, and removing or renaming any
public symbol requires a major-version bump preceded by a deprecation cycle of
at least one minor.

## [Unreleased]

### Renamed

- **Breaking: renamed.** The product is now Safety Toolkit. `0.1.0a6` is the
  first release as `sahajiva-safety-toolkit-adapters-mcp`; `0.1.0a5` was the
  last under the old name `safety-engineer-adapters-mcp`, which stays on PyPI
  and gets no new versions. Import it as
  `sahajiva.safety_toolkit.adapters.mcp`.
- The command is `safety-toolkit-mcp`, and its environment prefix is
  `SAFETY_TOOLKIT_MCP_`.
- The entries below use the new names, also for what was released before.

### Changed

- Docs MCP URLs in the config defaults and server and transport docstrings now
  use `mcp.sahajiva.org` instead of an unregistered placeholder host.

- Version is now `0.1.0a6`, shared by every Safety Toolkit package. Requires
  `sahajiva-safety-toolkit-core>=0.1.0a6`.

### Added

- Every emitted `TraceEvent` carries `schema_version`.

## [0.1.0a0] - 2026-05-23

Initial alpha release. Freezes the v0.1.0 contract for the MCP eval-server
adapter. Seventeen exported symbols spanning configuration, executors, policy,
the eval server, the three wire transports, and the build-asgi-app helper. The
public surface is locked at
`src/sahajiva/safety_toolkit/adapters/mcp/__init__.py::__all__`; a machine-checked
public-API regression test lands alongside the first stable `0.1.0`.

### Added

#### `sahajiva.safety_toolkit.adapters.mcp.config` (1 symbol)

Typed configuration for the eval server. Schema is immutable forward -- once
a field name ships here, it stays.

- `MCPEvalServerConfig` -- pydantic-settings model carrying `server_name`,
  `transport`, `host`, `port`, `allowed_origins`, `max_trace_bytes`,
  `judge_timeout_ms`, `policy_file`, `tool_executor`, and `tenant_id`.
  Reads from `SAFETY_TOOLKIT_MCP_*` environment variables and an
  optional `.env` file. Inherits `app_name` / `environment` /
  `log_level` from `sahajiva.safety_toolkit.core.Settings`.

#### `sahajiva.safety_toolkit.adapters.mcp.executors` (3 symbols)

Tool-execution abstractions. Each executor returns a fully-formed
`sahajiva.safety_toolkit.core.ToolResult` so the eval server's emit layer can stamp
the correct provenance without mutating return shapes.

- `ToolExecutor` -- runtime-checkable Protocol carrying
  `async def execute(tool_name, args, call_id) -> ToolResult`.
- `PassthroughExecutor` -- runs the underlying tool callable. Tool
  exceptions are caught and surfaced as `status="error"` results so the
  pipeline records failures instead of crashing.
- `SandboxExecutor` -- log-only executor returning deterministic stub
  results. Default behind `MCPEvalServerConfig.tool_executor="sandbox"`
  so an eval run never silently invokes a destructive tool.

#### `sahajiva.safety_toolkit.adapters.mcp.policy` (6 symbols)

Declarative tool-call rules with an explicit-deny default. Policies are
data, never code: YAML loading uses `yaml.safe_load`.

- `ToolPolicy` -- ordered list of `ToolRule`s; the first match wins.
  Default decision when no rule matches is `allow` per spec.
- `ToolRule` -- one `(matcher, action, reason)` triple.
- `ToolMatcher` -- matches on `tool_name` (exact or regex) plus
  optional `arg_pattern` regexes over the call's arguments.
- `PolicyAction` -- `Literal["allow", "deny", "transform"]`.
- `PolicyDecision` -- the rendered decision: action, optional reason,
  optional transformed args.
- `load_policy_file` -- YAML loader returning a validated
  `ToolPolicy`. Wraps `yaml.safe_load` errors and Pydantic validation
  failures in `sahajiva.safety_toolkit.core.errors.ConfigError`.

#### `sahajiva.safety_toolkit.adapters.mcp.server` (1 symbol)

The MCP eval server itself. Lazy-imported through the package's `__getattr__`
so callers without the `[server]` extra installed can still import the
configuration and policy surface.

- `MCPEvalServer` -- intercepts every `list_tools` and `call_tool`
  exchange, emits provenance-correct `TraceEvent`s into an in-process
  buffer (via the locked emit helpers in
  `_internal/trace_emit.py`), and dispatches calls to a configured
  executor. Implements `sahajiva.safety_toolkit.core.protocols.Adapter`.

#### `sahajiva.safety_toolkit.adapters.mcp.transport` (6 symbols)

Wire-transport handlers and the dispatcher that picks one. All three transports
satisfy the `MCPTransport` Protocol; `select_transport` chooses based on
`config.transport`. Lazy-imported through the package's `__getattr__`.

- `MCPTransport` -- runtime-checkable Protocol with a single
  `async def serve(runner)` method. Each implementation owns one of
  `stdio` / `http` / `sse`.
- `StdioTransport` -- bridges stdin/stdout to the MCP SDK's
  `stdio_server` context manager. Used by Claude Desktop / Cursor /
  Continue.
- `HttpTransport` -- StreamableHTTP transport (the spec-current MCP
  HTTP transport) wrapped in a Starlette ASGI app and served via
  uvicorn. Auth is intentionally absent in Phase 1.
- `SseTransport` -- legacy Server-Sent-Events transport
  (`GET /sse` + `POST /messages/{session_id}`) for clients that have
  not migrated to StreamableHTTP yet.
- `build_asgi_app` -- returns a deployment-ready Starlette app for
  `http` / `sse` transports. Use this when hosting the server inside
  an existing ASGI lifecycle (Fly.io, custom uvicorn / hypercorn).
- `select_transport` -- factory dispatching on
  `config.transport` to construct the matching transport instance.

### CLI

- `safety-toolkit-mcp` -- stdlib-`argparse` entry point declared via
  `[project.scripts]`. Subcommands: `serve [--transport {stdio,http,sse}]
  [--session-id ID] [--principal-id ID]`. Loads
  `MCPEvalServerConfig` from environment variables, instantiates
  `MCPEvalServer` with an empty tool list (production deployments
  build their own), and serves on the chosen transport. The CLI does
  not import the MCP SDK at module load time so `--help` works without
  the `[server]` extra. Exit codes: `0` clean shutdown, `1`
  configuration error, `2` runtime / argparse error.

### Notes

- The public API surface is enumerated in
  `src/sahajiva/safety_toolkit/adapters/mcp/__init__.py::__all__`. A
  machine-checked regression test (mirroring `packages/core`'s
  `test_public_api.py`) lands alongside the first stable `0.1.0`; any
  change to `__all__` until then is reviewed against this changelog.
- The package is published as a pre-release. A plain `pip install` or
  `uv add` selects it while no final release exists.
- The `[server]` extra (MCP SDK + uvicorn + PyYAML) is required for any
  code path that touches the server, transports, or YAML policy loading.
  The configuration types and the executor / policy classes work without
  the extra.

[Unreleased]: https://github.com/sahajiva/safety-toolkit/compare/adapters-mcp/v0.1.0a0...HEAD
[0.1.0a0]: https://github.com/sahajiva/safety-toolkit/releases/tag/adapters-mcp/v0.1.0a0
