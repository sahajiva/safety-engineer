# SPDX-License-Identifier: Apache-2.0

"""MCP server for the docs corpus.

Wires the :class:`ContentIndexer` from task 2 (``se-348``) onto the
official MCP Python SDK's low-level :class:`mcp.server.Server` so MCP
clients (Claude Desktop, Cursor, Continue, ad-hoc Python SDK scripts)
can list, read, and tool-call against the docs that ship in this repo.

Public surface (matches ``apps/docs-site/src/content/docs/community/
connect-via-mcp.md``):

* Resources -- ``docs://safety-engineer/<path>`` for every indexed page.
  ``read_resource`` returns the page's markdown body as a
  :class:`mcp.server.lowlevel.helper_types.ReadResourceContents` with
  ``mime_type="text/markdown"``. The user-facing guide promises clients
  "render the markdown natively" -- shipping the body unchanged is the
  contract.
* Tool ``get_page(path)`` -- convenience tool that returns the same
  markdown body as a single :class:`mcp.types.TextContent`. Some clients
  prefer tools over resources (e.g. agents that are not resource-aware);
  shipping both is the explicit Phase 1 design (see
  ``components/docs-mcp/overview.md`` §11 decision log).
* Tool ``search`` -- BM25 ranked search over the indexed corpus
  (backed by :class:`BM25Search` from ``se-53o``). Returns a JSON
  array of ``{path, title, score, snippet}`` objects packaged in a
  single :class:`mcp.types.TextContent`. The JSON encoding is what
  most MCP clients render most usefully today; structured-output is
  Phase 2.

Both transports are wired here:

* ``stdio`` -- local-development transport used by Claude Desktop /
  Cursor / Continue when spawning the server as a subprocess.
* ``http`` -- production transport for a hosted deployment per
  task 6 (``se-xuu``). Uses the StreamableHTTP session manager from the
  MCP SDK behind a Starlette ASGI app served by uvicorn. The same app
  also mounts ``/health`` (Fly health check) and ``/webhook`` (the
  GitHub refresh webhook from task 5, ``se-5dh``) so the deployed VM
  exposes one unified service for every responsibility this app owns.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.types import TextContent

from safety_engineer.core.errors import ConfigError
from safety_engineer_docs_mcp._internal.mcp_compat import create_server
from safety_engineer_docs_mcp.config import MCPDocsServerConfig
from safety_engineer_docs_mcp.content_indexer import ContentIndexer
from safety_engineer_docs_mcp.search import BM25Search
from safety_engineer_docs_mcp.webhook import WebhookHandler

if TYPE_CHECKING:
    from mcp.server import Server
    from mcp.types import Resource, Tool
    from starlette.applications import Starlette

__all__ = [
    "RESOURCE_URI_PREFIX",
    "MCPDocsServer",
]


RESOURCE_URI_PREFIX = "docs://safety-engineer/"
"""Public URI scheme for docs resources.

Locked as the public contract for MCP clients. The leading
``docs://safety-engineer/`` prefix is what
``apps/docs-site/src/content/docs/community/connect-via-mcp.md``
promises end-users; changing it would break every client config the
docs guide tells people to write.
"""

_GET_PAGE_TOOL_NAME = "get_page"
_SEARCH_TOOL_NAME = "search"
_SEARCH_DEFAULT_LIMIT = 10
_SEARCH_MAX_LIMIT = 50


class MCPDocsServer:
    """MCP server exposing the docs content as resources + ``get_page`` + ``search``.

    Args:
        config: :class:`MCPDocsServerConfig` carrying the server name
            and transport selection.
        indexer: A populated :class:`ContentIndexer`. The caller owns
            calling :meth:`ContentIndexer.reindex` before constructing
            the server and again whenever content needs refreshing
            (the GitHub webhook handler in ``se-5dh`` is the
            production refresh path).
        search: Optional :class:`BM25Search` instance. When omitted the
            server constructs one over ``indexer`` on its own; tests
            and the webhook refresh path can pass a shared instance so
            ``search.refresh()`` and ``indexer.reindex()`` stay in
            lockstep.

    Attributes:
        config: The configuration the server was constructed with.
        indexer: The content indexer the server reads through.
        search: The BM25 search instance backing the ``search`` tool.
    """

    def __init__(
        self,
        config: MCPDocsServerConfig,
        indexer: ContentIndexer,
        search: BM25Search | None = None,
    ) -> None:
        self.config = config
        self.indexer = indexer
        self.search = search if search is not None else BM25Search(indexer)
        self._mcp_server: Server[Any] = self._build_mcp_server()
        self._webhook_handler = WebhookHandler(config=config, indexer=indexer)

    @property
    def mcp_server(self) -> Server[Any]:
        """The underlying MCP SDK ``Server`` instance.

        Exposed so the transport layer (task 6, ``se-xuu``) and the
        in-memory client used by the test suite can drive the same
        instance the docs server registered handlers on. Treat as
        read-only; callers should not register additional handlers
        here -- that defeats the trace-provenance contract this server
        owns.
        """
        return self._mcp_server

    def _build_mcp_server(self) -> Server[Any]:
        """Build the SDK ``Server`` with the resource and tool handlers.

        Called once from ``__init__`` so the registration happens
        deterministically, regardless of how the server is later driven
        (stdio runner, in-memory test client, HTTP transport).
        """

        async def _list_resources() -> list[Resource]:
            return self._build_resource_list()

        async def _read_resource(uri: str) -> list[ReadResourceContents]:
            return self._read_resource(uri)

        async def _list_tools() -> list[Tool]:
            return self._build_tool_list()

        async def _call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
            return self._dispatch_tool_call(name, arguments)

        return create_server(
            self.config.server_name,
            list_tools=_list_tools,
            call_tool=_call_tool,
            list_resources=_list_resources,
            read_resource=_read_resource,
        )

    def _build_resource_list(self) -> list[Resource]:
        """One :class:`mcp.types.Resource` per indexed document.

        Resource metadata mirrors what the docs-site frontmatter already
        exposes -- ``title`` becomes the resource ``name`` and the
        sidebar label (when present) becomes the ``description``. The
        MIME type is fixed at ``text/markdown`` so MCP clients render
        the body natively per the user-facing guide.
        """
        from mcp.types import Resource

        resources: list[Resource] = []
        for path in self.indexer.all_paths():
            doc = self.indexer.get(path)
            # ``all_paths`` and ``get`` read the same dict; a missing
            # entry here would indicate a concurrent mutation we do
            # not support in Phase 1.
            if doc is None:  # pragma: no cover - defensive
                continue
            # Wire (camelCase) keys: field names differ between mcp 1.x and 2.x.
            resources.append(
                Resource.model_validate(
                    {
                        "uri": _uri_for_path(path),
                        "name": doc.title,
                        "description": doc.sidebar_label,
                        "mimeType": "text/markdown",
                    }
                )
            )
        return resources

    def _read_resource(self, uri: str) -> list[ReadResourceContents]:
        """Resolve ``uri`` to a markdown body, or raise :class:`ConfigError`.

        Raises:
            ConfigError: When ``uri`` does not start with
                ``docs://safety-engineer/`` or when the addressed path
                is not in the index. The MCP SDK turns this into a
                JSON-RPC error response the client surfaces verbatim --
                the structured ``error_code`` is what lets eval
                pipelines distinguish "client passed a wrong URI"
                from a transport failure.
        """
        path = _path_from_uri(uri)
        doc = self.indexer.get(path)
        if doc is None:
            raise ConfigError(
                f"Document not found at {uri}",
                resource_uri=str(uri),
                resource_path=path,
            )
        return [ReadResourceContents(content=doc.content, mime_type="text/markdown")]

    def _build_tool_list(self) -> list[Tool]:
        """Tool definitions advertised to clients.

        Two tools ship in Phase 1:

        * ``get_page`` -- single-page fetch by route-relative path.
        * ``search`` -- BM25 ranked search returning a JSON array of
          ``{path, title, score, snippet}`` objects.

        Both schemas use JSON-Schema draft-07 shape because that is
        what every MCP client implementation in the wild validates
        against today.
        """
        from mcp.types import Tool

        return [
            Tool.model_validate(
                {
                    "name": _GET_PAGE_TOOL_NAME,
                    "description": (
                        "Return the markdown content of a docs page by its "
                        "route-relative path (e.g. 'concepts/taxonomy')."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Route-relative path of the docs page, "
                                    "without leading slash or extension."
                                ),
                                "minLength": 1,
                            },
                        },
                        "required": ["path"],
                        "additionalProperties": False,
                    },
                }
            ),
            Tool.model_validate(
                {
                    "name": _SEARCH_TOOL_NAME,
                    "description": (
                        "BM25-ranked keyword search over the Safety Engineer "
                        "docs. Returns a JSON array of {path, title, score, "
                        "snippet} objects ordered by descending score."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Free-text search query.",
                                "minLength": 1,
                            },
                            "limit": {
                                "type": "integer",
                                "description": (
                                    f"Maximum number of hits to return (1-{_SEARCH_MAX_LIMIT})."
                                ),
                                "minimum": 1,
                                "maximum": _SEARCH_MAX_LIMIT,
                                "default": _SEARCH_DEFAULT_LIMIT,
                            },
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                }
            ),
        ]

    def _dispatch_tool_call(
        self,
        name: str,
        arguments: dict[str, Any],
    ) -> list[TextContent]:
        """Route a ``call_tool`` request to the right handler.

        Returns ``[TextContent]`` so the MCP SDK serialises the result
        as unstructured content; the docs server has no need for the
        SDK's structured-output path. Errors are returned as a single
        ``TextContent`` with the failure message rather than raised --
        the SDK treats raised exceptions as transport errors and most
        clients surface those much less helpfully than an in-band
        message body.
        """
        if name == _GET_PAGE_TOOL_NAME:
            return self._handle_get_page(arguments)
        if name == _SEARCH_TOOL_NAME:
            return self._handle_search(arguments)
        return [TextContent(type="text", text=f"Unknown tool: {name}")]

    def _handle_get_page(self, arguments: dict[str, Any]) -> list[TextContent]:
        """Return the markdown body for the requested ``path``.

        ``path`` validation is delegated to the SDK's input-schema
        check (``minLength: 1`` plus ``required``); by the time control
        reaches here ``arguments["path"]`` is guaranteed to be a
        non-empty string.
        """
        path = arguments["path"]
        if not isinstance(path, str):  # pragma: no cover - schema-guarded
            return [TextContent(type="text", text=f"Invalid path argument: {path!r}")]
        doc = self.indexer.get(path)
        if doc is None:
            return [TextContent(type="text", text=f"Not found: {path}")]
        return [TextContent(type="text", text=doc.content)]

    def _handle_search(self, arguments: dict[str, Any]) -> list[TextContent]:
        """Return JSON-encoded BM25 search hits for ``query``.

        ``query`` non-emptiness is schema-guaranteed (``minLength: 1``);
        ``limit`` is bounded by the input schema's ``minimum`` /
        ``maximum``. The response body is a single ``TextContent``
        whose ``text`` is a JSON array -- one object per hit with
        ``path``, ``title``, ``score``, and ``snippet``. Clients render
        the JSON natively; the structured-output path is Phase 2.
        """
        query = arguments["query"]
        if not isinstance(query, str):  # pragma: no cover - schema-guarded
            return [TextContent(type="text", text=f"Invalid query argument: {query!r}")]
        limit_raw = arguments.get("limit", _SEARCH_DEFAULT_LIMIT)
        if not isinstance(limit_raw, int):  # pragma: no cover - schema-guarded
            return [TextContent(type="text", text=f"Invalid limit argument: {limit_raw!r}")]
        hits = self.search.search(query, top_k=limit_raw)
        payload = [hit.model_dump() for hit in hits]
        return [TextContent(type="text", text=json.dumps(payload))]

    async def run(self) -> None:
        """Start the MCP server on the configured transport.

        ``stdio`` -- the local-development transport that Claude
        Desktop / Cursor / Continue use when spawning a server as a
        subprocess -- drives the SDK's stdio runner directly.
        ``http`` -- the production transport for
        a hosted deployment -- starts a uvicorn server hosting
        the StreamableHTTP ASGI app built by :meth:`build_asgi_app`.
        """
        if self.config.transport == "stdio":
            await self._run_stdio()
            return
        await self._run_http()

    async def _run_stdio(self) -> None:
        """Drive the SDK's stdio transport."""
        from mcp.server.stdio import stdio_server

        async with stdio_server() as (read_stream, write_stream):
            await self._mcp_server.run(
                read_stream,
                write_stream,
                self._mcp_server.create_initialization_options(),
            )

    async def _run_http(self) -> None:
        """Drive the StreamableHTTP transport via uvicorn.

        Builds the ASGI app from :meth:`build_asgi_app` (which mounts
        the MCP endpoint, ``/health``, and ``/webhook``) and serves it
        on :attr:`MCPDocsServerConfig.http_host` /
        :attr:`MCPDocsServerConfig.http_port`. Logs at ``info`` so
        Fly.io captures the startup banner + per-request lines.
        """
        import uvicorn

        app = self.build_asgi_app()
        uvicorn_config = uvicorn.Config(
            app,
            host=self.config.http_host,
            port=self.config.http_port,
            log_level="info",
        )
        await uvicorn.Server(uvicorn_config).serve()

    def build_asgi_app(self) -> Starlette:
        """Build the deployment-ready Starlette ASGI app.

        Routes:

        * ``Mount /mcp`` -- StreamableHTTP MCP transport (the route
          MCP clients connect to). The session manager is started
          inside the Starlette lifespan so its background task tree
          is torn down cleanly on shutdown.
        * ``GET /health`` -- liveness probe returning
          ``{"status": "ok"}``. Fly.io's HTTP service health check
          and any external uptime monitor hits this.
        * ``POST /webhook`` -- GitHub refresh webhook (task 5,
          ``se-5dh``). Delegates verification + dispatch to
          :class:`WebhookHandler`; the handler's structured response
          is mapped onto a JSON ``Response`` here.

        Returns:
            A Starlette app suitable for any ASGI host (uvicorn,
            hypercorn, gunicorn). Callers can host it themselves
            instead of calling :meth:`run` if they want to manage the
            event loop and bind socket directly.
        """
        import contextlib
        import json
        from collections.abc import AsyncIterator

        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import JSONResponse, Response
        from starlette.routing import Mount, Route

        manager = StreamableHTTPSessionManager(app=self._mcp_server)

        async def handle_mcp(scope: Any, receive: Any, send: Any) -> None:
            await manager.handle_request(scope, receive, send)

        async def handle_health(_: Request) -> Response:
            return JSONResponse({"status": "ok"})

        async def handle_webhook(request: Request) -> Response:
            body = await request.body()
            signature = request.headers.get("X-Hub-Signature-256")
            result = self._webhook_handler.handle(payload=body, signature=signature)
            return Response(
                content=json.dumps(result.body),
                status_code=result.status_code,
                media_type="application/json",
            )

        @contextlib.asynccontextmanager  # pyright: ignore[reportDeprecated]
        async def lifespan(_: Starlette) -> AsyncIterator[None]:
            async with manager.run():
                yield

        app = Starlette(
            routes=[
                Route("/health", endpoint=handle_health, methods=["GET"]),
                Route("/webhook", endpoint=handle_webhook, methods=["POST"]),
                Mount("/mcp", app=handle_mcp),
            ],
            lifespan=lifespan,
        )
        return app


def _uri_for_path(path: str) -> str:
    """Render an indexed path as the public ``docs://`` URI."""
    return f"{RESOURCE_URI_PREFIX}{path}"


def _path_from_uri(uri: Any) -> str:
    """Extract the route-relative path from a ``docs://`` URI.

    Raises:
        ConfigError: When ``uri`` does not start with the
            ``docs://safety-engineer/`` prefix the public contract
            promises. Callers above turn this into a JSON-RPC error
            so MCP clients see a clean failure rather than an
            internal traceback.
    """
    uri_str = str(uri)
    if not uri_str.startswith(RESOURCE_URI_PREFIX):
        raise ConfigError(
            f"Resource URI must start with {RESOURCE_URI_PREFIX!r}, got {uri_str!r}.",
            resource_uri=uri_str,
        )
    return uri_str[len(RESOURCE_URI_PREFIX) :]
