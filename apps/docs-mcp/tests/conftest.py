# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for ``safety_engineer_docs_mcp`` tests.

Centralises env-var isolation + ``.env`` sandboxing for every config
test in the suite. Mirrors the shape of
``packages/adapters-mcp/tests/conftest.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import importlib
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest

# mcp 1.x ships this in-memory helper; 2.x replaced it with ``mcp.Client``.
_V1_CONNECT: Any = getattr(
    importlib.import_module("mcp.shared.memory"),
    "create_connected_server_and_client_session",
    None,
)
# 2.x clients speak either the discover-based or the handshake-based protocol;
# exercise both. 1.x only has the handshake.
_CLIENT_MODES = ["handshake"] if _V1_CONNECT is not None else ["auto", "legacy"]


@contextlib.asynccontextmanager  # pyright: ignore[reportDeprecated]
async def _connect(target: Any, *, mode: str) -> AsyncIterator[Any]:
    """Connect a client to ``target``: an in-process Server or a client transport."""
    sdk: Any = importlib.import_module("mcp")
    if _V1_CONNECT is None:
        async with sdk.Client(target, mode=mode) as client:
            yield client
    elif hasattr(target, "__aenter__"):
        async with target as streams, sdk.ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            yield session
    else:
        async with _V1_CONNECT(target) as session:
            yield session


@pytest.fixture(scope="session", params=_CLIENT_MODES)
def mcp_connect(
    request: pytest.FixtureRequest,
) -> Callable[[Any], AbstractAsyncContextManager[Any]]:
    """``async with mcp_connect(server_or_transport) as client:`` on either SDK major."""
    return functools.partial(_connect, mode=request.param)


@pytest.fixture
def mcp_error() -> type[Exception]:
    """The exception the SDK client raises for a JSON-RPC error response."""
    exceptions: Any = importlib.import_module("mcp.shared.exceptions")
    return getattr(exceptions, "MCPError", None) or exceptions.McpError


@contextlib.asynccontextmanager  # pyright: ignore[reportDeprecated]
async def _serve_asgi(app: Any, port: int) -> AsyncIterator[None]:
    """Run ``app`` on a real uvicorn listener for the duration of the block."""
    uvicorn: Any = importlib.import_module("uvicorn")
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=1
        )
    )
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
        yield
    finally:
        server.should_exit = True
        await task


@pytest.fixture
def serve_asgi() -> Callable[[Any, int], AbstractAsyncContextManager[None]]:
    return _serve_asgi


@pytest.fixture
def free_port() -> int:
    """A localhost TCP port that was free a moment ago."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# Every env-var name any config test in this app may touch. Listing them
# in one place keeps the autouse fixture's wipe surface explicit; if a
# new env-var-driven field is added in a future task, it must be added
# here too or the new test stays flaky against a polluted shell.
_DOCS_MCP_ENV_VARS_UNDER_TEST: tuple[str, ...] = (
    # Docs-MCP-prefixed env vars covering each field on MCPDocsServerConfig.
    "SAFETY_ENGINEER_DOCS_MCP_SERVER_NAME",
    "SAFETY_ENGINEER_DOCS_MCP_TRANSPORT",
    "SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST",
    "SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT",
    "SAFETY_ENGINEER_DOCS_MCP_DOCS_CONTENT_ROOT",
    "SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET",
    "SAFETY_ENGINEER_DOCS_MCP_REFRESH_INTERVAL_SECONDS",
    # Inherited base-Settings fields plus a sentinel for "unknown env var".
    "SAFETY_ENGINEER_DOCS_MCP_APP_NAME",
    "SAFETY_ENGINEER_DOCS_MCP_ENVIRONMENT",
    "SAFETY_ENGINEER_DOCS_MCP_LOG_LEVEL",
    "SAFETY_ENGINEER_DOCS_MCP_NOT_A_FIELD",
)


@pytest.fixture(autouse=True)
def _clear_docs_mcp_env(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    """Strip ``SAFETY_ENGINEER_DOCS_MCP_*`` env vars before each test for isolation."""
    for var in _DOCS_MCP_ENV_VARS_UNDER_TEST:
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def isolated_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Chdir into a clean ``tmp_path`` so any ``.env`` lookup is sandboxed."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
