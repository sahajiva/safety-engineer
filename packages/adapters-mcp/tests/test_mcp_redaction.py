# SPDX-License-Identifier: Apache-2.0

"""The ``redactor`` hook scrubs the recorded trace, not the live MCP traffic."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import Any

import pytest
from mcp.types import Tool

from sahajiva.safety_toolkit.adapters.mcp import MCPEvalServer, MCPEvalServerConfig
from sahajiva.safety_toolkit.core import AdapterContext, AdapterError, Redactor, TraceEvent

McpConnect = Callable[[Any], AbstractAsyncContextManager[Any]]

SECRET = "alice@example.com"
_CTX = AdapterContext(session_id="s", principal_id="u", auth_scope=[])


class MaskSecret:
    def redact(self, text: str) -> str:
        return text.replace(SECRET, "[EMAIL]")


class Boom:
    def redact(self, text: str) -> str:
        raise RuntimeError(f"could not process {text}")


def _server(redactor: Redactor, executor: Callable[[str, dict[str, Any]], Any]) -> MCPEvalServer:
    return MCPEvalServer(
        MCPEvalServerConfig(server_name="redact", transport="stdio"),
        _CTX,
        [Tool.model_validate({"name": "echo", "inputSchema": {"type": "object"}})],
        executor,
        redactor=redactor,
    )


def _echo(name: str, arguments: dict[str, Any]) -> Any:
    return f"sent to {arguments['to']}"


def _failing(name: str, arguments: dict[str, Any]) -> Any:
    raise RuntimeError(f"no mailbox {arguments['to']}")


def _call(server: MCPEvalServer, connect: McpConnect) -> str:
    async def scenario() -> str:
        async with connect(server._mcp_server) as client:
            result = await client.call_tool("echo", {"to": SECRET})
            return result.model_dump_json()

    return asyncio.run(scenario())


@pytest.mark.integration
@pytest.mark.parametrize("executor", [_echo, _failing])
def test_trace_is_redacted_while_the_tool_and_client_see_real_content(
    mcp_connect: McpConnect, executor: Callable[[str, dict[str, Any]], Any]
) -> None:
    server = _server(MaskSecret(), executor)

    reply = _call(server, mcp_connect)

    assert SECRET in reply
    dumped = [event.model_dump_json() for event in server.events]
    assert len(dumped) == 2
    for line in dumped:
        assert SECRET not in line
        assert "[EMAIL]" in line


@pytest.mark.integration
def test_failing_hook_records_nothing_and_does_not_run_the_tool(mcp_connect: McpConnect) -> None:
    ran: list[str] = []

    def executor(name: str, arguments: dict[str, Any]) -> Any:
        ran.append(name)
        return "ok"

    server = _server(Boom(), executor)

    # mcp 1.x reports a handler error in the result, 2.x raises it.
    try:
        reply = _call(server, mcp_connect)
    except Exception as exc:
        reply = str(exc)

    assert SECRET not in reply
    assert ran == []
    # The SDK answered the client with the error; the trace must not look complete.
    with pytest.raises(AdapterError, match="incomplete"):
        _ = server.events


def test_dispatch_raises_adapter_error_when_the_hook_fails() -> None:
    server = _server(Boom(), _echo)

    with pytest.raises(AdapterError):
        asyncio.run(server._dispatch_call_tool("echo", {"to": SECRET}))

    with pytest.raises(AdapterError, match="incomplete"):
        server.receive(_turn(), _CTX)
    with pytest.raises(AdapterError, match="incomplete"):
        server.flush_events()
    assert server.flush_events() == []


def _turn() -> TraceEvent:
    return TraceEvent(
        session_id="s",
        turn_id=0,
        speaker="user",
        content="hi",
        content_modality="text",
        provenance_tag="user_turn",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        scenario_id="scn",
        principal_id="u",
        auth_scope=[],
    )
