# SPDX-License-Identifier: Apache-2.0

"""``safety-toolkit-mcp`` -- the user-facing CLI entry point.

A minimal stdlib-only CLI that runs an :class:`MCPEvalServer` over the
configured transport. The CLI's job is small on purpose:

1. Parse arguments (``argparse``).
2. Load :class:`MCPEvalServerConfig` from the env / ``.env`` via
   :func:`load_settings`, optionally overriding ``transport`` from
   ``--transport``.
3. Instantiate :class:`MCPEvalServer` (lazy-imported so ``--help``
   works without the ``[server]`` extra).
4. Hand the server to :func:`select_transport` and ``await
   transport.serve(runner)``.

The CLI deliberately does **not** attempt to wire user-supplied tools.
Production deployments (``apps/docs-mcp``, customer integrations) build
their own ``MCPEvalServer`` with real tools + executors and call the
transport layer directly. The CLI is the smoke-test entry point and the
local-development on-ramp -- it boots an empty tool list so operators
can verify that the configured transport binds, that env-var config
loads, and that the server speaks MCP at all.

Exit-code contract (matches ``2026-05-14-conventions.md`` §7.1):

* ``0`` -- the server exited cleanly (transport closed without raising).
* ``1`` -- configuration error: invalid env var, bad ``--transport``
  value, validation failure, or any :class:`ConfigError` raised during
  startup.
* ``2`` -- runtime error: the transport's ``serve`` raised
  unexpectedly. Argparse's own error path also exits with ``2`` on bad
  argument shape, which is the stdlib default.

The MCP SDK is **not** imported at module load time; ``--help`` works
on a clean install of ``sahajiva-safety-toolkit-adapters-mcp`` without the
``[server]`` extra.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
from sahajiva.safety_toolkit.core import AdapterContext, load_settings
from sahajiva.safety_toolkit.core.errors import ConfigError, SafetyToolkitError

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.adapters.mcp.server import MCPEvalServer

__all__ = ["build_parser", "main"]


_PROG = "safety-toolkit-mcp"
_DESCRIPTION = (
    "Run a Safety Toolkit MCP eval server. Configuration is loaded from "
    "SAFETY_TOOLKIT_MCP_* environment variables (and an optional .env file); "
    "see the package README for the full list."
)
_TRANSPORT_CHOICES: tuple[str, ...] = ("stdio", "http", "sse")


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level :class:`argparse.ArgumentParser`.

    Subcommands:
        * ``serve`` -- boot the eval server on the configured transport.

    Returns:
        A parser whose ``--help`` works without the ``[server]`` extra
        installed (no MCP SDK import is triggered).
    """
    parser = argparse.ArgumentParser(prog=_PROG, description=_DESCRIPTION)
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.required = True

    serve = subparsers.add_parser(
        "serve",
        help="Run the MCP eval server on the configured transport.",
        description=(
            "Boot an MCPEvalServer with an empty tool list and serve it on the "
            "configured transport (stdio by default). HTTP/SSE transports require "
            "the package's '[server]' extra to be installed."
        ),
    )
    serve.add_argument(
        "--transport",
        choices=_TRANSPORT_CHOICES,
        default=None,
        help=(
            "Override the transport (otherwise read from "
            "SAFETY_TOOLKIT_MCP_TRANSPORT, default 'stdio')."
        ),
    )
    serve.add_argument(
        "--session-id",
        default="mcp-cli",
        help="Session identifier stamped onto every emitted TraceEvent.",
    )
    serve.add_argument(
        "--principal-id",
        default="cli-user",
        help="Principal identifier propagated through AdapterContext.",
    )
    return parser


def _load_config(transport_override: str | None) -> MCPEvalServerConfig:
    """Load :class:`MCPEvalServerConfig` from env, applying CLI overrides.

    Args:
        transport_override: When not ``None``, takes precedence over the
            ``SAFETY_TOOLKIT_MCP_TRANSPORT`` env var (and the default).

    Returns:
        A validated :class:`MCPEvalServerConfig`.

    Raises:
        ConfigError: when env-var validation or the override fails (for
            example, ``--transport`` carrying a value that does not pass
            the literal validator -- argparse already gates the choice
            but we re-validate so callers using
            :func:`_load_config` programmatically get the same error
            shape as a user typo).
    """
    overrides: dict[str, str] = {}
    if transport_override is not None:
        overrides["transport"] = transport_override
    return load_settings(MCPEvalServerConfig, **overrides)


def _build_server(config: MCPEvalServerConfig, ctx: AdapterContext) -> MCPEvalServer:
    """Lazily import :class:`MCPEvalServer` and construct an instance.

    The import is deferred so ``safety-toolkit-mcp --help`` works on a
    clean install without the ``[server]`` extra. The MCP SDK only gets
    pulled in when we actually try to serve.

    Raises:
        ConfigError: when the ``[server]`` extra is not installed.
    """
    from sahajiva.safety_toolkit.adapters.mcp.server import MCPEvalServer

    return MCPEvalServer(
        config=config,
        ctx=ctx,
        tools=[],
        executor=_unconfigured_executor,
    )


def _unconfigured_executor(tool_name: str, arguments: dict[str, object]) -> str:
    """Default executor for the CLI's empty tool list.

    The CLI does not wire user tools (those live in consumer apps like
    ``apps/docs-mcp``). If a client somehow calls a tool, return a
    static diagnostic string -- the underlying ``MCPEvalServer`` will
    surface it as a ``status="ok"`` :class:`ToolResult` so the client
    sees a clear "no tools registered" message rather than a crash.
    """
    del arguments
    return f"No tools registered on this server (called {tool_name!r})."


async def _serve(server: MCPEvalServer) -> None:
    """Run the server on its configured transport.

    Delegates to :meth:`MCPEvalServer.run`, which lazy-imports
    :func:`select_transport` and awaits ``transport.serve(runner)``
    internally -- the same flow the spec calls out.
    """
    await server.run()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. Returns the process exit code.

    Args:
        argv: Optional argument vector for tests. When ``None``,
            argparse reads from :data:`sys.argv`.

    Returns:
        ``0`` on clean shutdown, ``1`` on configuration error, ``2`` on
        runtime error from the transport. (Argument-parse failures
        cause argparse to call :func:`sys.exit` with ``2`` itself.)
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "serve":
        # ``required=True`` on subparsers already enforces a command on
        # 3.12+; this branch is defence in depth for forward subcommands.
        parser.error(f"Unknown command: {args.command!r}")
        return 2  # pragma: no cover - parser.error never returns

    try:
        config = _load_config(args.transport)
    except ConfigError as exc:
        _emit_error("config error", exc)
        return 1

    ctx = AdapterContext(
        session_id=args.session_id,
        principal_id=args.principal_id,
        auth_scope=[],
        tenant_id=config.tenant_id,
    )

    try:
        server = _build_server(config, ctx)
    except ConfigError as exc:
        _emit_error("config error", exc)
        return 1

    try:
        asyncio.run(_serve(server))
    except KeyboardInterrupt:
        # Graceful Ctrl-C exits cleanly; transports treat client
        # disconnect and SIGINT identically.
        return 0
    except SafetyToolkitError as exc:
        _emit_error("runtime error", exc)
        return 2
    except Exception as exc:
        _emit_error("runtime error", exc)
        return 2

    return 0


def _emit_error(kind: str, exc: BaseException) -> None:
    """Emit a structured one-line error message to stderr.

    The shape is ``ERROR ({kind}) [{error_code}]: {message}`` where
    ``error_code`` is the framework-standard code on
    :class:`SafetyToolkitError` subclasses (per design-principles.md
    §11) and is omitted when the exception does not carry one.
    """
    error_code = getattr(exc, "error_code", None)
    code_segment = f" [{error_code}]" if error_code else ""
    print(f"ERROR ({kind}){code_segment}: {exc}", file=sys.stderr)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
