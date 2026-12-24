# SPDX-License-Identifier: Apache-2.0

"""End-to-end tests for the docs MCP server.

Per ``docs/superpowers/specs/components/docs-mcp/07-readme-and-tests.md``
the e2e test exercises the full server surface in-process via the MCP
Python SDK's in-memory transport:

1. ``list_resources`` returns one resource per indexed page (>=
   ``_MIN_RESOURCES`` against the real ``apps/docs-site`` content
   tree).
2. ``read_resource("docs://safety-engineer/<known-page>")`` returns
   well-formed markdown content.
3. ``call_tool("search", {"query": ...})`` returns a non-empty JSON
   array of hits whose paths are also in the resource list.
4. ``call_tool("get_page", {"path": ...})`` returns the same content
   the resource read returned.

The tests are hermetic -- they spin up an ``MCPDocsServer`` over the
on-disk docs content tree from ``apps/docs-site/src/content/docs/``
and connect through the SDK's in-memory client (see ``conftest.mcp_connect``).
They do **not** hit any hosted deployment;
CI stays self-contained and reliable. Manual verification against the
deployed endpoint is documented in the PR description per the spec's
§5 acceptance criterion 4.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, cast

import pytest

from safety_engineer_docs_mcp import (
    BM25Search,
    ContentIndexer,
    MCPDocsServer,
    MCPDocsServerConfig,
)

McpConnect = Callable[[Any], AbstractAsyncContextManager[Any]]


def _wire(result: Any) -> dict[str, Any]:
    """A client result as its wire (camelCase) JSON, identical on both SDK majors."""
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


# Lower bound on indexed pages. The real docs-site content tree carries
# considerably more than this; the threshold is a floor that catches
# "indexer found nothing" without flapping when pages are added or
# reorganised.
_MIN_RESOURCES = 5

# A page we know ships in the public docs tree (lives at
# ``apps/docs-site/src/content/docs/start/adversarial/quickstart.md``). Used to assert
# read_resource + get_page round-trip behaviour without depending on
# the indexer's exact frontmatter handling of nested sections.
_KNOWN_PAGE_PATH = "start/adversarial/quickstart"
_KNOWN_PAGE_URI = f"docs://safety-engineer/{_KNOWN_PAGE_PATH}"

# A search term that appears in many docs pages. The docs ship enough
# coverage of the taxonomy that BM25 will return at least one hit
# regardless of how the corpus shifts.
_SEARCH_QUERY = "taxonomy"


def _docs_content_root() -> Path:
    """Resolve the on-disk docs content tree the e2e tests index against.

    Walks up from this test file rather than hard-coding ``../..`` so
    the resolution survives both an in-tree checkout and the worktree
    layout under ``.claude/worktrees/<branch>/`` that the orchestrator
    drops sub-agents into.
    """
    here = Path(__file__).resolve()
    # apps/docs-mcp/tests/test_e2e.py -> apps/docs-mcp -> apps -> repo root
    repo_root = here.parents[3]
    return repo_root / "apps" / "docs-site" / "src" / "content" / "docs"


@pytest.fixture(scope="module")
def docs_content_root() -> Path:
    """Return the docs-site content root, skipping if it is missing.

    Module-scoped so the indexer + BM25 build happens once across all
    e2e tests; the corpus is large enough that re-indexing per test
    materially slows the run.
    """
    root = _docs_content_root()
    if not root.exists():  # pragma: no cover - layout safety check
        pytest.skip(
            f"docs-site content root not present at {root}; "
            "e2e tests require apps/docs-site to be checked out.",
        )
    return root


@pytest.fixture(scope="module")
def live_server(docs_content_root: Path) -> MCPDocsServer:
    """Spin up an MCPDocsServer over the real docs corpus.

    Pinned to the ``stdio`` transport so the in-memory MCP client can
    drive ``server.mcp_server`` directly without binding a real socket
    -- keeping the e2e test hermetic and CI-safe.
    """
    cfg = MCPDocsServerConfig(docs_content_root=docs_content_root, transport="stdio")
    indexer = ContentIndexer(docs_content_root)
    indexer.reindex()
    search = BM25Search(indexer)
    return MCPDocsServer(cfg, indexer, search=search)


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_list_resources_returns_indexed_pages(
    live_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """``list_resources`` returns at least ``_MIN_RESOURCES`` well-formed entries."""
    async with mcp_connect(live_server.mcp_server) as session:
        resources = _wire(await session.list_resources())["resources"]

    assert len(resources) >= _MIN_RESOURCES
    for resource in resources:
        assert resource["uri"].startswith("docs://safety-engineer/")
        assert resource["name"]
        assert resource["mimeType"] == "text/markdown"


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_read_resource_returns_markdown(
    live_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """``read_resource`` returns a non-empty markdown body for a known page."""
    async with mcp_connect(live_server.mcp_server) as session:
        contents = _wire(await session.read_resource(_KNOWN_PAGE_URI))["contents"]

    assert len(contents) == 1
    assert "blob" not in contents[0]
    assert contents[0]["text"].strip()
    assert contents[0]["mimeType"] == "text/markdown"


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_list_tools_advertises_search_and_get_page(
    live_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """``list_tools`` advertises both shipping Phase 1 tools."""
    async with mcp_connect(live_server.mcp_server) as session:
        tools = _wire(await session.list_tools())["tools"]

    assert sorted(t["name"] for t in tools) == ["get_page", "search"]


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_search_returns_hits_for_known_query(
    live_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """``search`` returns at least one hit for a docs-resident query."""
    async with mcp_connect(live_server.mcp_server) as session:
        # Cross-reference: every search hit must address an indexed
        # resource. Gather the resource paths first so the assertion
        # can prove the search tool and resource layer agree.
        resources = _wire(await session.list_resources())["resources"]
        tool_result = _wire(await session.call_tool("search", {"query": _SEARCH_QUERY, "limit": 5}))

    resource_paths = {r["uri"].removeprefix("docs://safety-engineer/") for r in resources}
    assert tool_result["isError"] is False
    assert len(tool_result["content"]) == 1
    assert tool_result["content"][0]["type"] == "text"

    hits = cast("list[dict[str, Any]]", json.loads(tool_result["content"][0]["text"]))
    assert isinstance(hits, list)
    assert len(hits) >= 1
    # The first hit defines the contract every entry must satisfy.
    for hit in hits:
        assert set(hit) == {"path", "title", "score", "snippet"}
        assert isinstance(hit["path"], str)
        assert isinstance(hit["title"], str)
        assert isinstance(hit["score"], (int, float))
        assert isinstance(hit["snippet"], str)
        assert hit["score"] > 0
        assert hit["path"] in resource_paths


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_e2e_get_page_matches_read_resource(
    live_server: MCPDocsServer, mcp_connect: McpConnect
) -> None:
    """``get_page`` returns the same body ``read_resource`` returns for the same path."""
    async with mcp_connect(live_server.mcp_server) as session:
        resource = _wire(await session.read_resource(_KNOWN_PAGE_URI))
        tool_result = _wire(await session.call_tool("get_page", {"path": _KNOWN_PAGE_PATH}))

    assert tool_result["isError"] is False
    assert len(tool_result["content"]) == 1
    # Identical bodies: the two surfaces are deliberately equivalent so
    # clients that prefer tools see the same content as clients that
    # prefer resources.
    assert tool_result["content"][0]["text"] == resource["contents"][0]["text"]
