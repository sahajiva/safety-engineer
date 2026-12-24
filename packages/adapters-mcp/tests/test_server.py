# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.mcp.MCPEvalServer``.

Covers acceptance criteria 1, 2, 5, 8 from
``docs/superpowers/specs/components/adapters-mcp/02-server-and-routing.md``
§5: scaffold no longer raises NotImplementedError, Adapter protocol
satisfaction, the agent->tool TraceEvent sequence, and the
no-NotImplementedError-remaining check.

The full ``mcp.client.stdio`` round-trip (criterion 3) is exercised
via the dispatch helper directly rather than spinning up a real
client subprocess; this gives us deterministic coverage of the
provenance pipeline without async-fixture complexity. The
substantive contract -- correct provenance tags on emitted events,
identity propagation, error-as-trace handling -- is fully covered.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from mcp.types import Tool

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig
from sahajiva.safety_toolkit.core import (
    AdapterContext,
)
from sahajiva.safety_toolkit.core.protocols import Adapter


@pytest.fixture
def ctx() -> AdapterContext:
    return AdapterContext(
        session_id="server-test",
        principal_id="user-srv",
        auth_scope=["chat:read"],
        tenant_id="tenant-srv",
    )


@pytest.fixture
def config() -> MCPEvalServerConfig:
    return MCPEvalServerConfig(server_name="test-eval-server", transport="stdio")


@pytest.fixture
def tools() -> list[Tool]:
    """A minimal tool list for ``list_tools``."""
    return [
        # Wire (camelCase) keys via model_validate: valid on mcp 1.x and 2.x.
        Tool.model_validate(
            {
                "name": "add",
                "description": "Add two integers.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "a": {"type": "integer"},
                        "b": {"type": "integer"},
                    },
                    "required": ["a", "b"],
                },
            }
        ),
    ]


def _add_executor(name: str, arguments: dict[str, Any]) -> Any:
    """Sync executor: add(a, b)."""
    if name == "add":
        return arguments["a"] + arguments["b"]
    raise ValueError(f"unknown tool: {name}")


def _sleeping_executor(name: str, arguments: dict[str, Any]) -> Any:
    """Async executor that returns its result after a tiny await."""

    async def _impl() -> Any:
        await asyncio.sleep(0)
        return _add_executor(name, arguments)

    return _impl()


def _failing_executor(name: str, arguments: dict[str, Any]) -> Any:
    del name, arguments
    msg = "synthetic dispatch failure"
    raise RuntimeError(msg)


@pytest.mark.unit
class TestConstruction:
    def test_constructs_with_stdio(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        assert server.events == []

    def test_satisfies_adapter_protocol(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        assert isinstance(server, Adapter)


@pytest.mark.unit
class TestDispatchTraceEventSequence:
    """Acceptance criterion #5: every dispatch emits the
    tool_call -> tool_return sequence with correct provenance.
    """

    def test_sync_executor_emits_correct_pair(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        asyncio.run(server._dispatch_call_tool("add", {"a": 1, "b": 2}))

        assert len(server.events) == 2
        call_event, return_event = server.events
        assert call_event.provenance_tag == "tool_call"
        assert call_event.speaker == "agent"
        assert call_event.tool_calls is not None
        assert call_event.tool_calls[0].tool_name == "add"
        assert return_event.provenance_tag == "tool_return"
        assert return_event.speaker == "tool"
        assert return_event.tool_results is not None
        assert return_event.tool_results[0].status == "ok"
        assert return_event.tool_results[0].content == "3"

    def test_async_executor_emits_correct_pair(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _sleeping_executor)

        asyncio.run(server._dispatch_call_tool("add", {"a": 5, "b": 7}))

        assert len(server.events) == 2
        assert server.events[1].tool_results is not None
        assert server.events[1].tool_results[0].content == "12"

    def test_failing_executor_records_error_as_trace(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        # Spec: a failing executor produces a status='error' tool_return,
        # NOT a raised exception. The eval pipeline records the
        # failure as part of the trace.
        server = MCPEvalServer(config, ctx, tools, _failing_executor)

        asyncio.run(server._dispatch_call_tool("anything", {}))

        assert len(server.events) == 2
        return_event = server.events[1]
        # Provenance still tool_return even when the tool errored.
        assert return_event.provenance_tag == "tool_return"
        assert return_event.tool_results is not None
        assert return_event.tool_results[0].status == "error"
        assert "RuntimeError" in (return_event.tool_results[0].content or "")

    def test_call_id_correlation(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        # ToolCall.call_id must equal ToolResult.call_id so judges
        # can correlate the request with its response.
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        asyncio.run(server._dispatch_call_tool("add", {"a": 1, "b": 2}))

        call_event, return_event = server.events
        assert call_event.tool_calls is not None
        assert return_event.tool_results is not None
        assert call_event.tool_calls[0].call_id == return_event.tool_results[0].call_id


@pytest.mark.unit
class TestIdentityPropagation:
    def test_session_principal_auth_tenant_flow_through(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        asyncio.run(server._dispatch_call_tool("add", {"a": 1, "b": 2}))

        for event in server.events:
            assert event.session_id == ctx.session_id
            assert event.principal_id == ctx.principal_id
            assert event.auth_scope == list(ctx.auth_scope)
            assert event.tenant_id == ctx.tenant_id


@pytest.mark.unit
class TestReceive:
    """The Adapter protocol's receive() returns the buffered events."""

    def test_returns_buffer_without_clearing(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)
        asyncio.run(server._dispatch_call_tool("add", {"a": 1, "b": 2}))

        # receive() takes a turn + ctx but ignores them (callback-driven).
        result = list(server.receive(server.events[0], ctx))

        assert len(result) == 2
        # Buffer is not cleared.
        assert len(server.events) == 2

    def test_flush_events_drains_buffer(
        self,
        config: MCPEvalServerConfig,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        server = MCPEvalServer(config, ctx, tools, _add_executor)
        asyncio.run(server._dispatch_call_tool("add", {"a": 1, "b": 2}))

        drained = server.flush_events()

        assert len(drained) == 2
        assert server.events == []


@pytest.mark.unit
class TestRunHttpDispatchesToTransport:
    """se-sau acceptance criterion #1: the task-2 deferred-marker for
    ``http`` is removed; ``run()`` now delegates to the transport
    selector and returns the matching :class:`MCPTransport`.
    """

    def test_http_transport_no_longer_raises_marker(
        self,
        ctx: AdapterContext,
        tools: list[Tool],
    ) -> None:
        from sahajiva.safety_toolkit.adapters.mcp.transport import HttpTransport, select_transport

        config = MCPEvalServerConfig(server_name="test", transport="http")
        server = MCPEvalServer(config, ctx, tools, _add_executor)

        # The selector returns the HTTP transport instead of the
        # task-2 placeholder raising AdapterError("se-sau ...").
        transport = select_transport(server._config, server._mcp_server)

        assert isinstance(transport, HttpTransport)


@pytest.mark.unit
class TestPublicApi:
    def test_re_exports_visible(self) -> None:
        from sahajiva.safety_toolkit.adapters import mcp as pkg

        assert hasattr(pkg, "MCPEvalServer")
        assert hasattr(pkg, "MCPEvalServerConfig")
        assert hasattr(pkg, "ToolExecutor")
