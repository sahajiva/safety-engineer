# SPDX-License-Identifier: Apache-2.0

"""The only place in this app that knows mcp 1.x from mcp 2.x.

1.x registers low-level ``Server`` handlers with decorators; 2.x takes them as
``on_*`` constructor arguments with ``(ctx, params)`` signatures and full
result objects. The SDK generation is detected by capability, never by version
string.

2.x also dropped behaviour the 1.x decorators performed; the 2.x branch
reproduces what clients of this server can observe:

* tool arguments are validated against the tool's ``inputSchema``;
* omitted arguments become ``{}``;
* tool exceptions become an ``isError`` result rather than a protocol error;
* a failed ``read_resource`` returns the exception message with error code 0
  (2.x would otherwise mask it as "Internal server error" on some protocols).

SDK objects are typed ``Any`` so strict type-checking passes on either major.
"""

from __future__ import annotations

import base64
import importlib
from collections.abc import Awaitable, Callable
from typing import Any

__all__ = ["create_server"]


ListTools = Callable[[], Awaitable[list[Any]]]
CallTool = Callable[[str, dict[str, Any]], Awaitable[list[Any]]]
ListResources = Callable[[], Awaitable[list[Any]]]
ReadResource = Callable[[str], Awaitable[list[Any]]]


def create_server(
    name: str,
    *,
    list_tools: ListTools,
    call_tool: CallTool,
    list_resources: ListResources,
    read_resource: ReadResource,
) -> Any:
    """Build a low-level ``mcp.server.Server`` with the handlers registered.

    Args:
        name: Server name advertised to clients.
        list_tools: Returns the ``mcp.types.Tool`` list. None of these tools
            may declare an ``outputSchema``.
        call_tool: Takes ``(tool_name, arguments)`` and returns content blocks.
        list_resources: Returns the ``mcp.types.Resource`` list.
        read_resource: Takes the URI as a string and returns
            ``ReadResourceContents`` items.

    Returns:
        The SDK ``Server`` instance.
    """
    server_cls: Any = importlib.import_module("mcp.server").Server
    if not hasattr(server_cls, "list_tools"):  # mcp 2.x: constructor registration
        return _create_server_v2(
            server_cls,
            name,
            list_tools=list_tools,
            call_tool=call_tool,
            list_resources=list_resources,
            read_resource=read_resource,
        )

    async def read_resource_v1(uri: Any) -> list[Any]:
        return await read_resource(str(uri))  # 1.x passes a pydantic AnyUrl

    server = server_cls(name)
    server.list_tools()(list_tools)
    server.call_tool()(call_tool)
    server.list_resources()(list_resources)
    server.read_resource()(read_resource_v1)
    return server


def _create_server_v2(
    server_cls: Any,
    name: str,
    *,
    list_tools: ListTools,
    call_tool: CallTool,
    list_resources: ListResources,
    read_resource: ReadResource,
) -> Any:
    types: Any = importlib.import_module("mcp.types")
    mcp_error: Any = importlib.import_module("mcp.shared.exceptions").MCPError
    jsonschema: Any = importlib.import_module("jsonschema")

    def error_result(message: str) -> Any:
        return types.CallToolResult.model_validate(
            {"content": [types.TextContent(type="text", text=message)], "isError": True}
        )

    def resource_contents(uri: str, item: Any) -> Any:
        if isinstance(item.content, bytes):
            return types.BlobResourceContents.model_validate(
                {
                    "uri": uri,
                    "mimeType": item.mime_type or "application/octet-stream",
                    "blob": base64.b64encode(item.content).decode(),
                }
            )
        return types.TextResourceContents.model_validate(
            {"uri": uri, "mimeType": item.mime_type or "text/plain", "text": item.content}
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
            return types.CallToolResult(content=await call_tool(params.name, arguments))
        # Not swallowed: the failure is returned to the client as the tool
        # result, which is what the 1.x decorator does.
        except Exception as exc:
            return error_result(str(exc))

    async def on_list_resources(_ctx: Any, _params: Any) -> Any:
        return types.ListResourcesResult(resources=await list_resources())

    async def on_read_resource(_ctx: Any, params: Any) -> Any:
        uri = str(params.uri)
        try:
            items = await read_resource(uri)
        except Exception as exc:
            raise mcp_error(code=0, message=str(exc)) from exc
        return types.ReadResourceResult(contents=[resource_contents(uri, i) for i in items])

    return server_cls(
        name,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
    )
