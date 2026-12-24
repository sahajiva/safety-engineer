# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.transport``.

Covers acceptance criteria from
``docs/superpowers/specs/components/adapters-mcp/05-http-sse-transport.md``
§5: ``select_transport`` dispatches on ``config.transport``;
``HttpTransport`` / ``SseTransport`` build deployable Starlette
ASGI apps; ``StdioTransport`` drives the SDK stdio context;
``build_asgi_app`` returns a ``Starlette`` instance suitable for
Fly.io / any ASGI host; the configured host / port flow into the
uvicorn config; CORS is wired from ``config.allowed_origins``; the
task-2 deferred marker is no longer reachable from ``run``.

Tests deliberately stop short of spinning a real uvicorn loop --
that would be an end-to-end test bound to a host port and requires
the orchestrator's network sandbox. Instead we assert the structure
of the ASGI app + the configuration handed to uvicorn, which is
what callers depend on.

Async paths are exercised via :func:`asyncio.run` (matching
``test_server.py``) rather than ``pytest-asyncio`` markers so the
test module stays robust to ``--strict-markers`` and to the
asyncio-marker registration timing of the pytest-asyncio plugin.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import MagicMock

import pytest
from mcp.types import Tool
from starlette.applications import Starlette
from starlette.testclient import TestClient

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig
from sahajiva.safety_toolkit.adapters.mcp.transport import (
    HttpTransport,
    MCPTransport,
    SseTransport,
    StdioTransport,
    build_asgi_app,
    select_transport,
)
from sahajiva.safety_toolkit.core import AdapterContext
from sahajiva.safety_toolkit.core.errors import AdapterError


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="transport-test",
        principal_id="user-tx",
        auth_scope=["chat:read"],
        tenant_id="tenant-tx",
    )


@pytest.fixture
def tools() -> list[Tool]:
    return [
        Tool.model_validate(
            {
                "name": "echo",
                "description": "Echo a value.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                    "required": ["value"],
                },
            }
        ),
    ]


def _executor(name: str, arguments: dict[str, Any]) -> Any:
    del name
    return arguments.get("value", "")


@pytest.fixture
def stdio_config() -> MCPEvalServerConfig:
    return MCPEvalServerConfig(server_name="t", transport="stdio")


@pytest.fixture
def http_config() -> MCPEvalServerConfig:
    return MCPEvalServerConfig(
        server_name="t",
        transport="http",
        host="127.0.0.1",
        port=18765,
    )


@pytest.fixture
def sse_config() -> MCPEvalServerConfig:
    return MCPEvalServerConfig(
        server_name="t",
        transport="sse",
        host="127.0.0.1",
        port=18766,
    )


@pytest.fixture
def server(
    http_config: MCPEvalServerConfig,
    ctx: AdapterContext,
    tools: list[Tool],
) -> MCPEvalServer:
    return MCPEvalServer(http_config, ctx, tools, _executor)


# ---------------------------------------------------------------------------
# select_transport factory
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSelectTransport:
    def test_stdio_returns_stdio_transport(
        self,
        stdio_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(stdio_config, ctx, tools, _executor)
        transport = select_transport(stdio_config, srv._mcp_server)

        assert isinstance(transport, StdioTransport)
        assert isinstance(transport, MCPTransport)

    def test_http_returns_http_transport(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        transport = select_transport(http_config, server._mcp_server)

        assert isinstance(transport, HttpTransport)
        assert isinstance(transport, MCPTransport)

    def test_sse_returns_sse_transport(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(sse_config, ctx, tools, _executor)
        transport = select_transport(sse_config, srv._mcp_server)

        assert isinstance(transport, SseTransport)
        assert isinstance(transport, MCPTransport)

    def test_unknown_transport_raises_adapter_error(
        self,
        server: MCPEvalServer,
    ) -> None:
        # The Literal type guards against this at type-check time;
        # the runtime guard exists for callers loading config from
        # untyped sources (raw YAML, env var coerced through a
        # non-pydantic path). A duck-typed stand-in proves the
        # runtime branch is reachable.
        class _BogusConfig:
            transport = "smoke-signal"

        with pytest.raises(AdapterError, match="Unknown transport"):
            select_transport(_BogusConfig(), server._mcp_server)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# StdioTransport
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestStdioTransport:
    def test_constructs(self, stdio_config: MCPEvalServerConfig) -> None:
        transport = StdioTransport(stdio_config)

        assert transport.config is stdio_config

    def test_serve_invokes_runner_with_streams(
        self,
        stdio_config: MCPEvalServerConfig,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Replace the SDK's stdio_server context with a fake yielding
        # sentinel streams; assert the runner gets them verbatim.
        from contextlib import asynccontextmanager

        sentinel_read = MagicMock(name="read_stream")
        sentinel_write = MagicMock(name="write_stream")

        @asynccontextmanager
        async def fake_stdio_server() -> AsyncGenerator[tuple[MagicMock, MagicMock]]:
            yield (sentinel_read, sentinel_write)

        import mcp.server.stdio as stdio_mod

        monkeypatch.setattr(stdio_mod, "stdio_server", fake_stdio_server)

        captured: dict[str, Any] = {}

        async def runner(read: Any, write: Any, init: Any) -> None:
            captured["read"] = read
            captured["write"] = write
            captured["init"] = init

        asyncio.run(StdioTransport(stdio_config).serve(runner))

        assert captured["read"] is sentinel_read
        assert captured["write"] is sentinel_write
        assert captured["init"] is None


# ---------------------------------------------------------------------------
# HttpTransport
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHttpTransport:
    def test_constructs(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        transport = HttpTransport(http_config, server._mcp_server)

        assert transport.config is http_config

    def test_build_app_returns_starlette(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        app = HttpTransport(http_config, server._mcp_server).build_app()

        assert isinstance(app, Starlette)

    def test_build_app_mounts_mcp_endpoint(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        app = HttpTransport(http_config, server._mcp_server).build_app()

        paths = {getattr(route, "path", None) for route in app.routes}

        assert "/mcp" in paths

    def test_build_app_no_cors_when_origins_empty(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        # Default allowed_origins=[]; CORS middleware should NOT be
        # attached (saves a per-request hop on the default deployment).
        assert http_config.allowed_origins == []

        app = HttpTransport(http_config, server._mcp_server).build_app()

        assert all("CORSMiddleware" not in repr(mw.cls) for mw in app.user_middleware)

    def test_build_app_attaches_cors_when_origins_set(
        self,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        config = MCPEvalServerConfig(
            server_name="t",
            transport="http",
            allowed_origins=["https://eval.example.com"],
        )
        srv = MCPEvalServer(config, ctx, tools, _executor)

        app = HttpTransport(config, srv._mcp_server).build_app()

        cors_middlewares = [mw for mw in app.user_middleware if "CORSMiddleware" in repr(mw.cls)]
        assert len(cors_middlewares) == 1

    def test_serve_binds_configured_host_and_port(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Capture the uvicorn.Config that ``serve`` constructs and
        # short-circuit ``Server.serve`` so the test does not bind a
        # real socket. This is the only way to verify acceptance #5
        # (server listens on configured host:port) without standing
        # up a real listener.
        captured: dict[str, Any] = {}

        class _FakeUvicornConfig:
            def __init__(self, app: Any, host: str, port: int, **kwargs: Any) -> None:
                captured["app"] = app
                captured["host"] = host
                captured["port"] = port
                captured["kwargs"] = kwargs

        class _FakeUvicornServer:
            def __init__(self, cfg: Any) -> None:
                captured["config"] = cfg

            async def serve(self) -> None:
                captured["served"] = True

        import uvicorn

        monkeypatch.setattr(uvicorn, "Config", _FakeUvicornConfig)
        monkeypatch.setattr(uvicorn, "Server", _FakeUvicornServer)

        async def _runner(*_args: Any, **_kw: Any) -> None:
            return None

        asyncio.run(HttpTransport(http_config, server._mcp_server).serve(_runner))

        assert captured["host"] == "127.0.0.1"
        assert captured["port"] == 18765
        assert captured["served"] is True
        assert isinstance(captured["app"], Starlette)


# ---------------------------------------------------------------------------
# SseTransport
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSseTransport:
    def test_constructs(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(sse_config, ctx, tools, _executor)
        transport = SseTransport(sse_config, srv._mcp_server)

        assert transport.config is sse_config

    def test_build_app_returns_starlette_with_sse_routes(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(sse_config, ctx, tools, _executor)

        app = SseTransport(sse_config, srv._mcp_server).build_app()

        assert isinstance(app, Starlette)
        paths = {getattr(route, "path", None) for route in app.routes}
        # Route path is "/sse"; Mount path is "/messages" (Starlette
        # strips the trailing slash from Mount.path internally).
        assert "/sse" in paths
        assert any(p and p.startswith("/messages") for p in paths)

    def test_build_app_attaches_cors_when_origins_set(
        self,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        config = MCPEvalServerConfig(
            server_name="t",
            transport="sse",
            allowed_origins=["https://browser.example.com"],
        )
        srv = MCPEvalServer(config, ctx, tools, _executor)

        app = SseTransport(config, srv._mcp_server).build_app()

        cors_middlewares = [mw for mw in app.user_middleware if "CORSMiddleware" in repr(mw.cls)]
        assert len(cors_middlewares) == 1

    def test_sse_app_404s_unknown_path(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        # Smoke check the Starlette app responds (proves wiring) by
        # asserting an unrouted path returns 404. Hitting /sse itself
        # would block waiting for an SSE client; that's covered by
        # the route inspection above.
        srv = MCPEvalServer(sse_config, ctx, tools, _executor)
        app = SseTransport(sse_config, srv._mcp_server).build_app()

        with TestClient(app) as client:
            response = client.get("/no-such-route")

        assert response.status_code == 404

    def test_serve_binds_configured_host_and_port(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        captured: dict[str, Any] = {}

        class _FakeUvicornConfig:
            def __init__(self, app: Any, host: str, port: int, **kwargs: Any) -> None:
                captured["app"] = app
                captured["host"] = host
                captured["port"] = port
                captured["kwargs"] = kwargs

        class _FakeUvicornServer:
            def __init__(self, cfg: Any) -> None:
                captured["config"] = cfg

            async def serve(self) -> None:
                captured["served"] = True

        import uvicorn

        monkeypatch.setattr(uvicorn, "Config", _FakeUvicornConfig)
        monkeypatch.setattr(uvicorn, "Server", _FakeUvicornServer)

        srv = MCPEvalServer(sse_config, ctx, tools, _executor)

        async def _runner(*_args: Any, **_kw: Any) -> None:
            return None

        asyncio.run(SseTransport(sse_config, srv._mcp_server).serve(_runner))

        assert captured["host"] == "127.0.0.1"
        assert captured["port"] == 18766
        assert captured["served"] is True


# ---------------------------------------------------------------------------
# build_asgi_app deployment helper
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBuildAsgiApp:
    def test_http_returns_starlette(
        self,
        http_config: MCPEvalServerConfig,
        server: MCPEvalServer,
    ) -> None:
        app = build_asgi_app(http_config, server._mcp_server)

        assert isinstance(app, Starlette)

    def test_sse_returns_starlette(
        self,
        sse_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(sse_config, ctx, tools, _executor)

        app = build_asgi_app(sse_config, srv._mcp_server)

        assert isinstance(app, Starlette)

    def test_stdio_raises(
        self,
        stdio_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(stdio_config, ctx, tools, _executor)

        with pytest.raises(AdapterError, match="requires transport='http'"):
            build_asgi_app(stdio_config, srv._mcp_server)


# ---------------------------------------------------------------------------
# MCPEvalServer.run -> transport integration
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMCPEvalServerRunIntegration:
    """se-sau acceptance criterion #1: ``MCPEvalServer.run`` no longer
    raises the task-2 deferred marker for ``http`` -- it dispatches
    through the transport selector.
    """

    def test_run_dispatches_through_select_transport(
        self,
        http_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        srv = MCPEvalServer(http_config, ctx, tools, _executor)

        called: dict[str, Any] = {}

        class _FakeTransport:
            async def serve(self, runner: Any) -> None:
                called["serve"] = True
                called["runner"] = runner

        from sahajiva.safety_toolkit.adapters.mcp import transport as transport_mod

        def fake_select(*_args: Any, **_kw: Any) -> _FakeTransport:
            return _FakeTransport()

        monkeypatch.setattr(transport_mod, "select_transport", fake_select)

        asyncio.run(srv.run())

        assert called["serve"] is True
        # The runner is the bound ``_stdio_runner`` method that
        # bridges the transport layer back to the MCP SDK Server.
        assert called["runner"].__name__ == "_stdio_runner"

    def test_stdio_runner_invokes_underlying_mcp_run(
        self,
        stdio_config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        srv = MCPEvalServer(stdio_config, ctx, tools, _executor)

        # Replace the SDK Server.run with a recording mock so the
        # bridge call is observable without a real stdio loop.
        recorded: dict[str, Any] = {}

        async def fake_run(read: Any, write: Any, init: Any) -> None:
            recorded["read"] = read
            recorded["write"] = write
            recorded["init"] = init

        srv._mcp_server.run = fake_run  # type: ignore[method-assign]

        asyncio.run(srv._stdio_runner("R", "W", None))

        assert recorded["read"] == "R"
        assert recorded["write"] == "W"
        # init_options is replaced by the server's defaults rather
        # than passed through verbatim.
        assert recorded["init"] is not None


# ---------------------------------------------------------------------------
# Public re-exports
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicReExports:
    def test_transport_symbols_visible_on_package_root(self) -> None:
        from sahajiva.safety_toolkit.adapters import mcp as pkg

        for name in (
            "HttpTransport",
            "MCPTransport",
            "SseTransport",
            "StdioTransport",
            "build_asgi_app",
            "select_transport",
        ):
            assert hasattr(pkg, name), name
