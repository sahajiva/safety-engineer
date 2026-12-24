# SPDX-License-Identifier: Apache-2.0

"""Overlapping ``call_tool`` requests on one ``MCPEvalServer``, on mcp 1.x and 2.x."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from mcp.types import Tool

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig
from sahajiva.safety_toolkit.core import AdapterContext, TraceEvent

McpConnect = Callable[[Any], AbstractAsyncContextManager[Any]]


class GatedTool:
    """Echoes ``tag``, but only once the test releases that tag's call."""

    def __init__(self) -> None:
        self.started: dict[str, asyncio.Event] = {}
        self.gates: dict[str, asyncio.Event] = {}
        for tag in ("first", "second"):
            self.started[tag] = asyncio.Event()
            self.gates[tag] = asyncio.Event()

    async def __call__(self, name: str, arguments: dict[str, Any]) -> str:
        tag = arguments["tag"]
        self.started[tag].set()
        await self.gates[tag].wait()
        return f"result for {tag}"


def _server(executor: GatedTool) -> MCPEvalServer:
    return MCPEvalServer(
        MCPEvalServerConfig(server_name="concurrent", transport="stdio"),
        AdapterContext(session_id="s", principal_id="u", auth_scope=[]),
        [Tool.model_validate({"name": "echo", "inputSchema": {"type": "object"}})],
        executor,
    )


def _assert_coherent(events: list[TraceEvent]) -> None:
    """Turn ids are unique and rising; every return answers its own call."""
    assert [e.turn_id for e in events] == [1, 2, 3, 4]
    tags = {c.call_id: c.args["tag"] for e in events for c in e.tool_calls or []}
    returns = {r.call_id: r.content for e in events for r in e.tool_results or []}
    assert len(tags) == 2
    assert returns == {call_id: f"result for {tag}" for call_id, tag in tags.items()}


@pytest.mark.integration
@pytest.mark.parametrize(
    "release_order", [("first", "second"), ("second", "first")], ids=["fifo", "lifo"]
)
def test_overlapping_calls_each_get_their_own_result(
    mcp_connect: McpConnect, release_order: tuple[str, str]
) -> None:
    async def scenario() -> tuple[dict[str, str], list[TraceEvent]]:
        tool = GatedTool()
        server = _server(tool)
        async with asyncio.timeout(10), mcp_connect(server._mcp_server) as client:
            calls: dict[str, asyncio.Task[Any]] = {}
            for tag in ("first", "second"):
                calls[tag] = asyncio.create_task(client.call_tool("echo", {"tag": tag}))
                await tool.started[tag].wait()
            for tag in release_order:
                tool.gates[tag].set()
                await calls[tag]
            replies = {tag: call.result().content[0].text for tag, call in calls.items()}
        return replies, server.events

    replies, events = asyncio.run(scenario())

    assert replies == {"first": "result for first", "second": "result for second"}
    _assert_coherent(events)


@pytest.mark.integration
def test_draining_while_calls_are_in_flight_keeps_turn_ids_unique(
    mcp_connect: McpConnect,
) -> None:
    async def scenario() -> list[TraceEvent]:
        tool = GatedTool()
        server = _server(tool)
        async with asyncio.timeout(10), mcp_connect(server._mcp_server) as client:
            first = asyncio.create_task(client.call_tool("echo", {"tag": "first"}))
            await tool.started["first"].wait()
            drained = server.flush_events()
            second = asyncio.create_task(client.call_tool("echo", {"tag": "second"}))
            await tool.started["second"].wait()
            tool.gates["first"].set()
            await first
            tool.gates["second"].set()
            await second
        return drained + server.flush_events()

    _assert_coherent(asyncio.run(scenario()))


@pytest.mark.unit
def test_draining_an_idle_server_restarts_turn_ids() -> None:
    async def scenario() -> list[list[int]]:
        tool = GatedTool()
        server = _server(tool)
        batches: list[list[int]] = []
        for tag in ("first", "second"):
            tool.gates[tag].set()
            await server._dispatch_call_tool("echo", {"tag": tag})
            batches.append([e.turn_id for e in server.flush_events()])
        return batches

    assert asyncio.run(scenario()) == [[1, 2], [1, 2]]
