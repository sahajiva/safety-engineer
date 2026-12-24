# SPDX-License-Identifier: Apache-2.0

"""Real MCP client -> ``MCPEvalServer`` round trips, on mcp 1.x and 2.x.

Every assertion here must hold on both SDK majors: the wire responses and the
emitted :class:`TraceEvent` sequence are the adapter's contract.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from mcp.types import Tool

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig, build_asgi_app
from sahajiva.safety_toolkit.core import AdapterContext

McpConnect = Callable[[Any], AbstractAsyncContextManager[Any]]
ServeAsgi = Callable[[Any, int], AbstractAsyncContextManager[None]]

_ADD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    "required": ["a", "b"],
}

_ADD_TRACE: list[tuple[Any, ...]] = [
    (1, "agent", "tool_call", [("call-1", "add", {"a": 1, "b": 2})], []),
    (2, "tool", "tool_return", [], [("call-1", "ok", "3")]),
]


def _wire(result: Any) -> dict[str, Any]:
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


def _executor(name: str, arguments: dict[str, Any]) -> Any:
    if name == "add":
        return arguments["a"] + arguments["b"]
    if name == "echo_args":
        return repr(arguments)
    raise RuntimeError("synthetic dispatch failure")


def _make_server(transport: str = "stdio", **add_tool_fields: Any) -> MCPEvalServer:
    tools = [
        Tool.model_validate({"name": "add", "inputSchema": _ADD_SCHEMA, **add_tool_fields}),
        Tool.model_validate({"name": "echo_args", "inputSchema": {"type": "object"}}),
        Tool.model_validate({"name": "boom", "inputSchema": {"type": "object"}}),
    ]
    return MCPEvalServer(
        MCPEvalServerConfig.model_validate({"server_name": "rt", "transport": transport}),
        AdapterContext(session_id="rt", principal_id="u", auth_scope=[], tenant_id="t"),
        tools,
        _executor,
    )


def _trace_shape(server: MCPEvalServer) -> list[tuple[Any, ...]]:
    return [
        (
            event.turn_id,
            event.speaker,
            event.provenance_tag,
            [(c.call_id, c.tool_name, c.args) for c in event.tool_calls or []],
            [(r.call_id, r.status, r.content) for r in event.tool_results or []],
        )
        for event in server.events
    ]


def _call(
    server: MCPEvalServer, connect: McpConnect, name: str, arguments: dict[str, Any] | None
) -> dict[str, Any]:
    async def scenario() -> dict[str, Any]:
        async with connect(server._mcp_server) as client:
            return _wire(await client.call_tool(name, arguments))

    return asyncio.run(scenario())


@pytest.mark.integration
class TestInMemoryRoundTrip:
    def test_list_tools(self, mcp_connect: McpConnect) -> None:
        server = _make_server()

        async def scenario() -> dict[str, Any]:
            async with mcp_connect(server._mcp_server) as client:
                return _wire(await client.list_tools())

        tools = asyncio.run(scenario())["tools"]

        assert [t["name"] for t in tools] == ["add", "echo_args", "boom"]
        assert tools[0]["inputSchema"] == _ADD_SCHEMA
        assert server.events == []

    def test_call_tool_returns_text_and_emits_trace(self, mcp_connect: McpConnect) -> None:
        server = _make_server()

        result = _call(server, mcp_connect, "add", {"a": 1, "b": 2})

        assert result["content"] == [{"type": "text", "text": "3"}]
        assert result["isError"] is False
        assert _trace_shape(server) == _ADD_TRACE

    def test_invalid_arguments_are_rejected_before_any_trace(self, mcp_connect: McpConnect) -> None:
        server = _make_server()

        result = _call(server, mcp_connect, "add", {"a": "one", "b": 2})

        assert result["isError"] is True
        assert result["content"][0]["text"] == (
            "Input validation error: 'one' is not of type 'integer'"
        )
        assert server.events == []

    def test_omitted_arguments_reach_executor_as_empty_dict(self, mcp_connect: McpConnect) -> None:
        server = _make_server()

        result = _call(server, mcp_connect, "echo_args", None)

        assert result["content"][0]["text"] == "{}"
        assert _trace_shape(server)[0][3] == [("call-1", "echo_args", {})]

    def test_executor_failure_is_recorded_not_raised(self, mcp_connect: McpConnect) -> None:
        server = _make_server()

        result = _call(server, mcp_connect, "boom", {})

        message = "executor raised RuntimeError: synthetic dispatch failure"
        assert result["isError"] is False
        assert result["content"][0]["text"] == message
        assert _trace_shape(server)[1][4] == [("call-1", "error", message)]

    def test_output_schema_without_structured_output_is_an_error(
        self, mcp_connect: McpConnect
    ) -> None:
        server = _make_server(outputSchema={"type": "object"})

        result = _call(server, mcp_connect, "add", {"a": 1, "b": 2})

        assert result["isError"] is True
        assert result["content"][0]["text"] == (
            "Output validation error: outputSchema defined but no structured output returned"
        )
        # The tool did run, so the exchange is still traced.
        assert _trace_shape(server) == _ADD_TRACE


@pytest.mark.integration
class TestLiveTransports:
    """Real bytes on a real pipe / socket, driven by the SDK's own clients."""

    def test_stdio_via_cli(self, mcp_connect: McpConnect) -> None:
        stdio: Any = importlib.import_module("mcp.client.stdio")
        params = stdio.StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "sahajiva.safety_toolkit.adapters.mcp.cli",
                "serve",
                "--transport",
                "stdio",
            ],
        )

        async def scenario() -> tuple[dict[str, Any], dict[str, Any]]:
            async with asyncio.timeout(30), mcp_connect(stdio.stdio_client(params)) as client:
                return _wire(await client.list_tools()), _wire(await client.call_tool("x", {}))

        listed, called = asyncio.run(scenario())

        assert listed["tools"] == []
        assert called["content"][0]["text"] == "No tools registered on this server (called 'x')."

    @pytest.mark.parametrize(
        ("transport", "path", "client_module", "client_name"),
        [
            ("http", "/mcp/", "mcp.client.streamable_http", "streamable_http_client"),
            ("sse", "/sse", "mcp.client.sse", "sse_client"),
        ],
    )
    def test_network_transport(
        self,
        transport: str,
        path: str,
        client_module: str,
        client_name: str,
        mcp_connect: McpConnect,
        serve_asgi: ServeAsgi,
        free_port: int,
    ) -> None:
        server = _make_server(transport)
        app = build_asgi_app(server._config, server._mcp_server)
        client_factory = getattr(importlib.import_module(client_module), client_name)

        async def scenario() -> dict[str, Any]:
            async with asyncio.timeout(30), serve_asgi(app, free_port):
                target = client_factory(f"http://127.0.0.1:{free_port}{path}")
                async with mcp_connect(target) as client:
                    return _wire(await client.call_tool("add", {"a": 1, "b": 2}))

        result = asyncio.run(scenario())

        assert result["content"] == [{"type": "text", "text": "3"}]
        assert _trace_shape(server) == _ADD_TRACE
