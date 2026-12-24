# SPDX-License-Identifier: Apache-2.0

"""Public API for ``safety_engineer_docs_mcp``.

This app is the docs MCP server. It is not deployed yet and is **not**
published to PyPI -- there is no SDK contract here, only a service.

This module re-exports the configuration class so callers (the entry
point in task 6 (se-xuu), tests, and any sub-task code that lands
between tasks 2-5) can import it from the package root rather than
reaching into ``safety_engineer_docs_mcp.config`` directly.

The full set of server / indexer / search / webhook symbols lands in
the follow-up tasks:

* ``02-content-indexer.md`` (se-348) -- markdown indexer.
* ``03-server-resources.md`` (se-wed) -- MCP server + ``get_page`` tool.
* ``04-search-tool.md`` (se-53o) -- BM25 search tool.
* ``05-webhook-refresh.md`` (se-5dh) -- GitHub webhook handler.
* ``06-fly-deploy.md`` (se-xuu) -- Fly.io deployment + main entry point.
* ``07-readme-and-tests.md`` (se-lv2) -- README + e2e test.

Anything not listed in :data:`__all__` -- including any module under
``safety_engineer_docs_mcp._internal`` -- is private and may change at
any time.
"""

from __future__ import annotations

from safety_engineer_docs_mcp.config import MCPDocsServerConfig
from safety_engineer_docs_mcp.content_indexer import ContentIndexer, DocumentContent
from safety_engineer_docs_mcp.search import BM25Search, SearchHit
from safety_engineer_docs_mcp.server import MCPDocsServer
from safety_engineer_docs_mcp.webhook import (
    WebhookHandler,
    WebhookResponse,
    verify_github_signature,
)

__all__ = [
    "BM25Search",
    "ContentIndexer",
    "DocumentContent",
    "MCPDocsServer",
    "MCPDocsServerConfig",
    "SearchHit",
    "WebhookHandler",
    "WebhookResponse",
    "verify_github_signature",
]
