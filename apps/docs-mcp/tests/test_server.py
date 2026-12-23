# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety_engineer_docs_mcp.server``.

Acceptance criteria covered (per ``docs/superpowers/specs/components/
docs-mcp/03-server-resources.md`` §5):

* AC1 -- ``MCPDocsServer.__init__`` no longer raises ``NotImplementedError``.
* AC2 -- ``list_resources`` returns one ``Resource`` per indexed page.
* AC3 -- ``read_resource(uri)`` returns the page content.
* AC4 -- ``get_page(path)`` tool returns the page content.
* AC5 -- ``get_page`` for an unknown path returns a "Not found" message.
* AC6 -- stdio transport works end-to-end via the in-memory MCP client.
* AC7 -- ``http`` transport ASGI app exposes ``/health``, ``/webhook``,
  and ``/mcp`` per task 6 (``se-xuu``).
* AC8 -- Coverage >= 85% on ``server.py`` (enforced by ``--cov-fail-under`` runs).
* AC9 -- Type-check passes (``pyright`` strict).
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, cast

import pytest
from mcp.types import TextContent

from safety_engineer.core import ConfigError
from safety_engineer_docs_mcp import (
    ContentIndexer,
    MCPDocsServer,
    MCPDocsServerConfig,
)
from safety_engineer_docs_mcp.server import (
    RESOURCE_URI_PREFIX,
    _path_from_uri,  # pyright: ignore[reportPrivateUsage]
    _uri_for_path,  # pyright: ignore[reportPrivateUsage]
)

McpConnect = Callable[[Any], AbstractAsyncContextManager[Any]]


def _wire(result: Any) -> dict[str, Any]:
    """A client result as its wire (camelCase) JSON, identical on both SDK majors."""
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


def _write(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def _seed_corpus(root: Path) -> None:
    """Three docs pages -- enough variety to exercise list / read / tool calls."""
    _write(root / "index.md", "---\ntitle: Home\n---\n\nWelcome to the docs.\n")
    _write(
        root / "concepts" / "taxonomy.md",
        "---\ntitle: Taxonomy\nsidebar_label: Tax\n---\n\nL1 to L4.\n",
    )
    _write(
        root / "guides" / "write-a-judge.md",
        "---\ntitle: Write a Judge\n---\n\nImplement Judge protocol.\n",
    )


@pytest.fixture
def populated_server(tmp_path: Path) -> MCPDocsServer:
    """An MCPDocsServer wired to an indexer over a three-doc fixture corpus."""
    _seed_corpus(tmp_path)
    cfg = MCPDocsServerConfig(docs_content_root=tmp_path, transport="stdio")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()
    return MCPDocsServer(cfg, indexer)


# ---------------------------------------------------------------------------
# AC1 -- constructor stops raising NotImplementedError + DI shape
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_constructor_no_longer_raises(tmp_path: Path) -> None:
    cfg = MCPDocsServerConfig(docs_content_root=tmp_path, transport="stdio")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    server = MCPDocsServer(cfg, indexer)

    assert server.config is cfg
    assert server.indexer is indexer
    assert server.mcp_server is not None


@pytest.mark.unit
def test_constructor_works_with_empty_index(tmp_path: Path) -> None:
    """An empty content tree is a legitimate state -- the server still constructs."""
    cfg = MCPDocsServerConfig(docs_content_root=tmp_path, transport="stdio")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    server = MCPDocsServer(cfg, indexer)

    assert server.indexer.count == 0


# ---------------------------------------------------------------------------
# AC2 / AC3 / AC4 / AC5 -- handlers return the right shapes (direct).
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_resource_list_one_per_indexed_page(
    populated_server: MCPDocsServer,
) -> None:
    resources = populated_server._build_resource_list()  # pyright: ignore[reportPrivateUsage]

    uris = {str(r.uri) for r in resources}
    assert uris == {
        f"{RESOURCE_URI_PREFIX}index",
        f"{RESOURCE_URI_PREFIX}concepts/taxonomy",
        f"{RESOURCE_URI_PREFIX}guides/write-a-judge",
    }
    by_uri = {str(r.uri): r for r in resources}
    taxonomy = by_uri[f"{RESOURCE_URI_PREFIX}concepts/taxonomy"]
    assert taxonomy.name == "Taxonomy"
    assert taxonomy.description == "Tax"
    assert _wire(taxonomy)["mimeType"] == "text/markdown"


@pytest.mark.unit
def test_build_resource_list_handles_missing_sidebar_label(
    populated_server: MCPDocsServer,
) -> None:
    by_uri = {str(r.uri): r for r in populated_server._build_resource_list()}  # pyright: ignore[reportPrivateUsage]
    home = by_uri[f"{RESOURCE_URI_PREFIX}index"]

    assert home.description is None


@pytest.mark.unit
def test_read_resource_returns_markdown_body(populated_server: MCPDocsServer) -> None:
    contents = populated_server._read_resource(  # pyright: ignore[reportPrivateUsage]
        cast("Any", f"{RESOURCE_URI_PREFIX}concepts/taxonomy"),
    )

    assert len(contents) == 1
    assert contents[0].mime_type == "text/markdown"
    assert "L1 to L4." in cast("str", contents[0].content)


@pytest.mark.unit
def test_read_resource_unknown_path_raises_config_error(
    populated_server: MCPDocsServer,
) -> None:
    with pytest.raises(ConfigError) as exc:
        populated_server._read_resource(  # pyright: ignore[reportPrivateUsage]
            cast("Any", f"{RESOURCE_URI_PREFIX}does-not-exist"),
        )

    assert "does-not-exist" in str(exc.value)


@pytest.mark.unit
def test_read_resource_rejects_foreign_uri_scheme(
    populated_server: MCPDocsServer,
) -> None:
    with pytest.raises(ConfigError):
        populated_server._read_resource(cast("Any", "https://example.com/foo"))  # pyright: ignore[reportPrivateUsage]


@pytest.mark.unit
def test_build_tool_list_advertises_get_page_and_search(
    populated_server: MCPDocsServer,
) -> None:
    tools = populated_server._build_tool_list()  # pyright: ignore[reportPrivateUsage]

    names = sorted(t.name for t in tools)
    assert names == ["get_page", "search"]
    by_name = {t.name: t for t in tools}
    get_page_schema = _wire(by_name["get_page"])["inputSchema"]
    assert get_page_schema["type"] == "object"
    assert "path" in get_page_schema["properties"]
    assert get_page_schema["required"] == ["path"]
    search_schema = _wire(by_name["search"])["inputSchema"]
    assert "query" in search_schema["properties"]
    assert search_schema["required"] == ["query"]


@pytest.mark.unit
def test_dispatch_get_page_returns_markdown(populated_server: MCPDocsServer) -> None:
    result = populated_server._dispatch_tool_call(  # pyright: ignore[reportPrivateUsage]
        "get_page",
        {"path": "concepts/taxonomy"},
    )

    assert len(result) == 1
    assert isinstance(result[0], TextContent)
    assert "L1 to L4." in result[0].text


@pytest.mark.unit
def test_dispatch_get_page_unknown_returns_not_found(
    populated_server: MCPDocsServer,
) -> None:
    result = populated_server._dispatch_tool_call(  # pyright: ignore[reportPrivateUsage]
        "get_page",
        {"path": "made/up/path"},
    )

    assert len(result) == 1
    assert result[0].text.startswith("Not found:")
    assert "made/up/path" in result[0].text


@pytest.mark.unit
def test_dispatch_unknown_tool_returns_message(
    populated_server: MCPDocsServer,
) -> None:
    result = populated_server._dispatch_tool_call(  # pyright: ignore[reportPrivateUsage]
        "not_a_tool",
        {"foo": "bar"},
    )

    assert len(result) == 1
    assert "Unknown tool" in result[0].text
    assert "not_a_tool" in result[0].text


# ---------------------------------------------------------------------------
# AC6 -- end-to-end MCP client round-trip via in-memory transport.
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_list_resources(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    async with mcp_connect(populated_server.mcp_server) as session:
        resources = _wire(await session.list_resources())["resources"]

    by_uri = {r["uri"]: r for r in resources}
    assert len(resources) == 3
    assert by_uri[f"{RESOURCE_URI_PREFIX}concepts/taxonomy"] == {
        "uri": f"{RESOURCE_URI_PREFIX}concepts/taxonomy",
        "name": "Taxonomy",
        "description": "Tax",
        "mimeType": "text/markdown",
    }


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_read_resource(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    uri = f"{RESOURCE_URI_PREFIX}guides/write-a-judge"
    async with mcp_connect(populated_server.mcp_server) as session:
        contents = _wire(await session.read_resource(uri))["contents"]

    assert len(contents) == 1
    assert set(contents[0]) == {"uri", "mimeType", "text"}
    assert contents[0]["uri"] == uri
    assert contents[0]["mimeType"] == "text/markdown"
    assert "Implement Judge protocol." in contents[0]["text"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_read_unknown_resource_surfaces_the_message(
    populated_server: MCPDocsServer, mcp_connect: McpConnect, mcp_error: type[Exception]
) -> None:
    uri = f"{RESOURCE_URI_PREFIX}does-not-exist"
    async with mcp_connect(populated_server.mcp_server) as session:
        with pytest.raises(mcp_error) as exc:
            await session.read_resource(uri)

    error = cast("Any", exc.value).error
    assert error.code == 0
    assert f"Document not found at {uri}" in error.message


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_list_tools(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    async with mcp_connect(populated_server.mcp_server) as session:
        tools = _wire(await session.list_tools())["tools"]

    assert sorted(t["name"] for t in tools) == ["get_page", "search"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_call_get_page(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    async with mcp_connect(populated_server.mcp_server) as session:
        result = _wire(await session.call_tool("get_page", {"path": "concepts/taxonomy"}))

    assert result["isError"] is False
    assert len(result["content"]) == 1
    assert "L1 to L4." in result["content"][0]["text"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_get_page_unknown_path(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    async with mcp_connect(populated_server.mcp_server) as session:
        result = _wire(await session.call_tool("get_page", {"path": "missing"}))

    assert result["content"][0]["text"].startswith("Not found:")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_trip_get_page_rejects_empty_path(
    populated_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """Schema enforcement: ``minLength: 1`` is checked before the handler runs."""
    async with mcp_connect(populated_server.mcp_server) as session:
        result = _wire(await session.call_tool("get_page", {"path": ""}))

    assert result["isError"] is True
    assert result["content"][0]["text"].startswith("Input validation error:")


# ---------------------------------------------------------------------------
# Real transports: bytes on a pipe / socket, driven by the SDK's own clients.
# ---------------------------------------------------------------------------


async def _exercise(session: Any) -> None:
    resources = _wire(await session.list_resources())["resources"]
    assert len(resources) == 3
    uri = f"{RESOURCE_URI_PREFIX}concepts/taxonomy"
    page = _wire(await session.read_resource(uri))["contents"][0]["text"]
    called = _wire(await session.call_tool("get_page", {"path": "concepts/taxonomy"}))
    assert called["content"][0]["text"] == page


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_stdio_via_entry_point(tmp_path: Path, mcp_connect: McpConnect) -> None:
    _seed_corpus(tmp_path)
    stdio: Any = importlib.import_module("mcp.client.stdio")
    params = stdio.StdioServerParameters(
        command=sys.executable,
        args=["-m", "safety_engineer_docs_mcp.main"],
        env={
            "SAFETY_ENGINEER_DOCS_MCP_TRANSPORT": "stdio",
            "SAFETY_ENGINEER_DOCS_MCP_DOCS_CONTENT_ROOT": str(tmp_path),
        },
    )

    async with asyncio.timeout(30), mcp_connect(stdio.stdio_client(params)) as session:
        await _exercise(session)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_streamable_http(
    populated_server: MCPDocsServer,
    mcp_connect: McpConnect,
    serve_asgi: Callable[[Any, int], AbstractAsyncContextManager[None]],
    free_port: int,
) -> None:
    client: Any = importlib.import_module("mcp.client.streamable_http")
    url = f"http://127.0.0.1:{free_port}/mcp/"

    async with (
        asyncio.timeout(30),
        serve_asgi(populated_server.build_asgi_app(), free_port),
        mcp_connect(client.streamable_http_client(url)) as session,
    ):
        await _exercise(session)


# ---------------------------------------------------------------------------
# AC -- task 6 (se-xuu): http transport ASGI app exposes /health, /webhook, /mcp.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_asgi_app_exposes_required_routes(populated_server: MCPDocsServer) -> None:
    """The Fly.io deploy depends on /health, /webhook, and /mcp being mounted."""
    app = populated_server.build_asgi_app()

    paths: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        if isinstance(path, str):
            paths.add(path)

    assert "/health" in paths
    assert "/webhook" in paths
    assert "/mcp" in paths


@pytest.mark.unit
def test_build_asgi_app_health_returns_ok(populated_server: MCPDocsServer) -> None:
    """The /health endpoint is what Fly.io's health check polls."""
    from starlette.testclient import TestClient

    app = populated_server.build_asgi_app()
    # Use TestClient without ``with`` so the StreamableHTTP session
    # manager's lifespan is not started -- /health is independent of
    # the MCP transport and we want this test to stay hermetic.
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.unit
def test_build_asgi_app_webhook_returns_403_when_secret_unset(
    populated_server: MCPDocsServer,
) -> None:
    """No secret configured -> 403 disabled (per WebhookHandler contract)."""
    from starlette.testclient import TestClient

    app = populated_server.build_asgi_app()
    client = TestClient(app)
    response = client.post("/webhook", content=b"{}")

    assert response.status_code == 403
    body = response.json()
    assert body["status"] == "disabled"
    assert body["error_code"] == "webhook_disabled"


# ---------------------------------------------------------------------------
# Helper functions / URI scheme contract.
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_uri_for_path_uses_docs_safety_engineer_prefix() -> None:
    assert _uri_for_path("concepts/taxonomy") == "docs://safety-engineer/concepts/taxonomy"


@pytest.mark.unit
def test_path_from_uri_round_trips_for_valid_uris() -> None:
    assert _path_from_uri(f"{RESOURCE_URI_PREFIX}guides/write-a-judge") == "guides/write-a-judge"


@pytest.mark.unit
def test_path_from_uri_rejects_foreign_scheme() -> None:
    with pytest.raises(ConfigError) as exc:
        _path_from_uri("https://example.com/foo")

    assert exc.value.error_code == "E1008"
    assert "docs://safety-engineer" in str(exc.value)


@pytest.mark.unit
def test_resource_uri_prefix_matches_user_facing_guide() -> None:
    """Locked: the connect-via-mcp.md guide promises this exact prefix."""
    assert RESOURCE_URI_PREFIX == "docs://safety-engineer/"
