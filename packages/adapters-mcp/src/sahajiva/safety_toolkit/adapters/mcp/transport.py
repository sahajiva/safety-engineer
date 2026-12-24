# SPDX-License-Identifier: Apache-2.0

"""HTTP / SSE / stdio transport handlers for :class:`MCPEvalServer`.

This module isolates the wire-transport layer from the routing /
provenance core in :mod:`sahajiva.safety_toolkit.adapters.mcp.server`. The
server owns the MCP ``Server`` instance and the trace-emission
discipline; the transport classes here own only the bytes-on-the-wire
plumbing (stdio pipes / Starlette ASGI app / uvicorn loop).

Three transports ship in Phase 1:

* :class:`StdioTransport` -- local MCP clients (Claude Desktop /
  Cursor / Continue) connect over stdio.
* :class:`HttpTransport` -- StreamableHTTP transport (the MCP
  spec-current HTTP transport) for remote clients connecting to
  ``mcp.sahajiva.org``.
* :class:`SseTransport` -- legacy Server-Sent-Events transport, kept
  alongside StreamableHTTP for clients that have not migrated yet.

All three satisfy the :class:`MCPTransport` protocol; the
:func:`select_transport` factory dispatches on
:class:`MCPEvalServerConfig.transport`.

The MCP SDK + ASGI runtime are gated behind the ``[server]`` extra
(see ``pyproject.toml``). This module is import-safe without the
extra installed -- every SDK import is lazy, inside the methods that
need it. Constructing an :class:`HttpTransport` / :class:`SseTransport`
without the extra raises a :class:`~sahajiva.safety_toolkit.core.errors.ConfigError`
with the install hint.

Auth is **not** in scope for Phase 1 (per
``05-http-sse-transport.md`` §8); HTTP / SSE bind to
``config.host:config.port`` unauthenticated. CORS comes from
``config.allowed_origins``.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from sahajiva.safety_toolkit.adapters.mcp.config import MCPEvalServerConfig
from sahajiva.safety_toolkit.core.errors import AdapterError, ConfigError

if TYPE_CHECKING:
    from starlette.applications import Starlette

__all__ = [
    "HttpTransport",
    "MCPTransport",
    "ServerRunner",
    "SseTransport",
    "StdioTransport",
    "build_asgi_app",
    "select_transport",
]


ServerRunner = Callable[[Any, Any, Any], Awaitable[None]]
"""Callback that drives the MCP ``Server`` over a (read, write, init) triple.

Each transport hands the MCP SDK's read/write streams plus
initialization options to this callback. :class:`MCPEvalServer` wires
its internal ``mcp.server.Server.run`` here so the transport layer
does not import the routing core directly.
"""


@runtime_checkable
class MCPTransport(Protocol):
    """Wire-transport contract for :class:`MCPEvalServer`.

    Each implementation owns the bytes-on-the-wire concern for one of
    ``stdio`` / ``http`` / ``sse``. :meth:`serve` blocks until the
    transport's listen loop exits (e.g. stdio EOF, uvicorn shutdown).
    """

    async def serve(self, runner: ServerRunner) -> None:
        """Listen on the configured transport and dispatch messages.

        Args:
            runner: Callback that the transport invokes with the MCP
                SDK's ``(read_stream, write_stream, init_options)``
                triple to drive the routing core.
        """
        ...


class StdioTransport:
    """stdio transport for local MCP clients.

    Bridges stdin / stdout to the MCP SDK's ``stdio_server`` async
    context manager. Used by Claude Desktop / Cursor / Continue when
    they spawn the eval server as a subprocess.
    """

    def __init__(self, config: MCPEvalServerConfig) -> None:
        self._config = config
        self._verify_extra_installed()

    @property
    def config(self) -> MCPEvalServerConfig:
        return self._config

    @staticmethod
    def _verify_extra_installed() -> None:
        if importlib.util.find_spec("mcp.server.stdio") is None:  # pragma: no cover - install gate
            raise ConfigError(
                "StdioTransport requires the 'server' extra. Install with: "
                "pip install 'sahajiva-safety-toolkit-adapters-mcp[server]'",
            )

    async def serve(self, runner: ServerRunner) -> None:
        from mcp.server.stdio import stdio_server

        async with stdio_server() as (read_stream, write_stream):
            await runner(read_stream, write_stream, None)


class HttpTransport:
    """StreamableHTTP transport for remote MCP clients.

    Wraps :class:`mcp.server.streamable_http_manager.StreamableHTTPSessionManager`
    in a Starlette ASGI app and serves it via uvicorn. The session
    manager handles MCP session tracking; this class only owns the
    ASGI routing + uvicorn lifecycle. Auth is intentionally absent in
    Phase 1.

    Bind address comes from :attr:`MCPEvalServerConfig.host` and
    :attr:`MCPEvalServerConfig.port`. CORS allow-list comes from
    :attr:`MCPEvalServerConfig.allowed_origins`.
    """

    def __init__(self, config: MCPEvalServerConfig, mcp_server: Any) -> None:
        self._config = config
        self._mcp_server = mcp_server
        self._verify_extra_installed()

    @property
    def config(self) -> MCPEvalServerConfig:
        return self._config

    @staticmethod
    def _verify_extra_installed() -> None:
        missing = [
            module_name
            for module_name in (
                "mcp.server.streamable_http_manager",
                "starlette.applications",
                "uvicorn",
            )
            if importlib.util.find_spec(module_name) is None
        ]
        if missing:  # pragma: no cover - install gate
            raise ConfigError(
                "HttpTransport requires the 'server' extra. Install with: "
                "pip install 'sahajiva-safety-toolkit-adapters-mcp[server]'",
            )

    def build_app(self) -> Starlette:
        """Build the Starlette ASGI app exposing the StreamableHTTP endpoint.

        The returned app is suitable for deployment to any ASGI host
        (Fly.io, Cloudflare Workers via wrappers, Hypercorn, etc.) --
        callers that want to host the app themselves can call this
        directly instead of :meth:`serve`.
        """
        import contextlib
        from collections.abc import AsyncIterator

        from starlette.applications import Starlette
        from starlette.routing import Mount

        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

        manager = StreamableHTTPSessionManager(app=self._mcp_server)

        async def handle_mcp(scope: Any, receive: Any, send: Any) -> None:
            await manager.handle_request(scope, receive, send)

        @contextlib.asynccontextmanager  # pyright: ignore[reportDeprecated]
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with manager.run():
                yield

        app = Starlette(
            routes=[Mount("/mcp", app=handle_mcp)],
            lifespan=lifespan,
        )
        return _wrap_cors(app, self._config.allowed_origins)

    async def serve(self, runner: ServerRunner) -> None:
        # The runner is unused in HTTP mode: the StreamableHTTP session
        # manager drives the MCP Server directly. The argument is
        # accepted to satisfy the MCPTransport protocol so callers can
        # treat all transports uniformly.
        del runner
        import uvicorn

        app = self.build_app()
        uvicorn_config = uvicorn.Config(
            app,
            host=self._config.host,
            port=self._config.port,
            log_level="info",
        )
        await uvicorn.Server(uvicorn_config).serve()


class SseTransport:
    """Server-Sent-Events transport for MCP clients on the legacy wire.

    Kept alongside :class:`HttpTransport` because some MCP clients
    have not migrated to StreamableHTTP yet. The two endpoints --
    ``GET /sse`` for the event stream and ``POST /messages/`` for
    client->server messages -- are the canonical SSE shape from the
    MCP SDK example.
    """

    def __init__(self, config: MCPEvalServerConfig, mcp_server: Any) -> None:
        self._config = config
        self._mcp_server = mcp_server
        self._verify_extra_installed()

    @property
    def config(self) -> MCPEvalServerConfig:
        return self._config

    @staticmethod
    def _verify_extra_installed() -> None:
        missing = [
            module_name
            for module_name in (
                "mcp.server.sse",
                "starlette.applications",
                "uvicorn",
            )
            if importlib.util.find_spec(module_name) is None
        ]
        if missing:  # pragma: no cover - install gate
            raise ConfigError(
                "SseTransport requires the 'server' extra. Install with: "
                "pip install 'sahajiva-safety-toolkit-adapters-mcp[server]'",
            )

    def build_app(self) -> Starlette:
        """Build the Starlette ASGI app exposing the SSE endpoints.

        Routes:
            * ``GET /sse`` -- opens the SSE stream.
            * ``POST /messages/{session_id}`` -- client->server
              messages, mounted under ``/messages/``.
        """
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import Response
        from starlette.routing import Mount, Route

        from mcp.server.sse import SseServerTransport

        sse_transport = SseServerTransport("/messages/")

        async def handle_sse(request: Request) -> Response:
            async with sse_transport.connect_sse(
                request.scope,
                request.receive,
                request._send,  # pyright: ignore[reportPrivateUsage]
            ) as (read_stream, write_stream):
                await self._mcp_server.run(
                    read_stream,
                    write_stream,
                    self._mcp_server.create_initialization_options(),
                )
            return Response()

        app = Starlette(
            routes=[
                Route("/sse", endpoint=handle_sse, methods=["GET"]),
                Mount("/messages/", app=sse_transport.handle_post_message),
            ],
        )
        return _wrap_cors(app, self._config.allowed_origins)

    async def serve(self, runner: ServerRunner) -> None:
        # SSE drives the MCP Server inline (see build_app's handle_sse
        # closure); the runner argument is part of the MCPTransport
        # protocol but not used here.
        del runner
        import uvicorn

        app = self.build_app()
        uvicorn_config = uvicorn.Config(
            app,
            host=self._config.host,
            port=self._config.port,
            log_level="info",
        )
        await uvicorn.Server(uvicorn_config).serve()


def build_asgi_app(config: MCPEvalServerConfig, mcp_server: Any) -> Starlette:
    """Build the deployment-ready Starlette app for ``http`` / ``sse``.

    Useful for callers that want to host the ASGI app themselves
    (Fly.io, custom uvicorn / hypercorn lifecycle) without invoking
    :meth:`HttpTransport.serve` / :meth:`SseTransport.serve` directly.

    Args:
        config: Server config; ``transport`` must be ``"http"`` or
            ``"sse"``.
        mcp_server: The underlying ``mcp.server.Server`` instance to
            host.

    Returns:
        A Starlette app pre-wired with the transport's routes and the
        configured CORS allow-list.

    Raises:
        AdapterError: If ``config.transport`` is ``"stdio"`` (stdio is
            not an ASGI transport) or an unknown value.
    """
    if config.transport == "http":
        return HttpTransport(config, mcp_server).build_app()
    if config.transport == "sse":
        return SseTransport(config, mcp_server).build_app()
    raise AdapterError(
        f"build_asgi_app requires transport='http' or 'sse', got {config.transport!r}",
        operation="build_asgi_app",
        transport=config.transport,
    )


def select_transport(config: MCPEvalServerConfig, mcp_server: Any) -> MCPTransport:
    """Return the :class:`MCPTransport` matching ``config.transport``.

    Args:
        config: Server config carrying ``transport`` plus the host /
            port / CORS knobs the HTTP / SSE transports consume.
        mcp_server: The underlying ``mcp.server.Server`` instance the
            HTTP / SSE transports drive. Unused for stdio (which
            receives the runner via :meth:`MCPTransport.serve`).

    Returns:
        A :class:`StdioTransport`, :class:`HttpTransport`, or
        :class:`SseTransport` depending on ``config.transport``.

    Raises:
        AdapterError: If ``config.transport`` is an unknown value.
            (The Literal type guards against this at type-check time;
            the runtime check is for callers loading config from
            untyped sources.)
    """
    if config.transport == "stdio":
        return StdioTransport(config)
    if config.transport == "http":
        return HttpTransport(config, mcp_server)
    if config.transport == "sse":
        return SseTransport(config, mcp_server)
    raise AdapterError(
        f"Unknown transport {config.transport!r}",
        operation="select_transport",
        transport=config.transport,
    )


def _wrap_cors(app: Starlette, allowed_origins: list[str]) -> Starlette:
    """Wrap ``app`` in Starlette's CORS middleware if origins are set.

    An empty allow-list (the default) means no cross-origin requests
    are accepted, so we skip the middleware entirely rather than
    installing a no-op that adds latency on every request.
    """
    if not allowed_origins:
        return app
    from starlette.middleware import Middleware
    from starlette.middleware.cors import CORSMiddleware

    # Re-wrap by adding middleware. Starlette's user_middleware is
    # the canonical attribute; appending here is the documented way to
    # add middleware after Starlette() construction.
    app.user_middleware.append(
        Middleware(
            CORSMiddleware,
            allow_origins=list(allowed_origins),
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )
    )
    # Force middleware stack rebuild on next request.
    app.middleware_stack = None
    return app
