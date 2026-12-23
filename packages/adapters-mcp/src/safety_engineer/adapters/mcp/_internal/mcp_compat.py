# SPDX-License-Identifier: Apache-2.0

"""The only place in this package that knows mcp 1.x from mcp 2.x.

1.x registers low-level ``Server`` handlers with decorators; 2.x takes them as
``on_*`` constructor arguments with ``(ctx, params)`` signatures and full
result objects. The SDK generation is detected by capability, never by version
string.

2.x also dropped behaviour the 1.x ``call_tool`` decorator performed. The 2.x
branch reproduces it, because it decides what reaches the executor (and so what
is traced) and what the client sees:

* arguments are validated against the tool's ``inputSchema`` before dispatch;
* omitted arguments become ``{}``;
* exceptions become an ``isError`` tool result rather than a protocol error;
* a tool declaring ``outputSchema`` gets an error result, since handlers here
  only produce unstructured content.

SDK objects are typed ``Any`` so strict type-checking passes on either major.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["create_server"]


ListTools = Callable[[], Awaitable[list[Any]]]
CallTool = Callable[[str, dict[str, Any]], Awaitable[list[Any]]]


def create_server(name: str, *, list_tools: ListTools, call_tool: CallTool) -> Any:
    """Build a low-level ``mcp.server.Server`` with the handlers registered.

    Args:
        name: Server name advertised to clients.
        list_tools: Returns the ``mcp.types.Tool`` list.
        call_tool: Takes ``(tool_name, arguments)`` and returns content blocks.

    Returns:
        The SDK ``Server`` instance.

    Raises:
        ImportError: If the ``mcp`` package is not installed.
    """
    server_cls: Any = importlib.import_module("mcp.server").Server
    if hasattr(server_cls, "list_tools"):  # mcp 1.x: decorator registration
        server = server_cls(name)
        server.list_tools()(list_tools)
        server.call_tool()(call_tool)
        return server
    return _create_server_v2(server_cls, name, list_tools=list_tools, call_tool=call_tool)


def _create_server_v2(
    server_cls: Any, name: str, *, list_tools: ListTools, call_tool: CallTool
) -> Any:
    types: Any = importlib.import_module("mcp.types")
    jsonschema: Any = importlib.import_module("jsonschema")

    def error_result(message: str) -> Any:
        return types.CallToolResult.model_validate(
            {"content": [types.TextContent(type="text", text=message)], "isError": True}
        )

    async def on_list_tools(_ctx: Any, _params: Any) -> Any:
        return types.ListToolsResult(tools=await list_tools())

    async def on_call_tool(_ctx: Any, params: Any) -> Any:
        arguments: dict[str, Any] = params.arguments or {}
        try:
            tool = next((t for t in await list_tools() if t.name == params.name), None)
            if tool is not None:
                try:
                    jsonschema.validate(instance=arguments, schema=tool.input_schema)
                except jsonschema.ValidationError as exc:
                    return error_result(f"Input validation error: {exc.message}")
            content = await call_tool(params.name, arguments)
            if tool is not None and tool.output_schema is not None:
                return error_result(
                    "Output validation error: outputSchema defined but no structured "
                    "output returned"
                )
            return types.CallToolResult(content=content)
        # Not swallowed: the failure is returned to the client as the tool
        # result, which is what the 1.x decorator does.
        except Exception as exc:
            return error_result(str(exc))

    return server_cls(name, on_list_tools=on_list_tools, on_call_tool=on_call_tool)
