# SPDX-License-Identifier: Apache-2.0

"""Entry point for the docs MCP server.

This is what the Fly.io Docker image's ``CMD`` invokes (see
``apps/docs-mcp/Dockerfile``). Loads :class:`MCPDocsServerConfig` from
the environment, reindexes the content tree, and runs the configured
transport (``stdio`` for local dev, ``http`` for the production
hosted deployment).

Run locally:

    SAFETY_ENGINEER_DOCS_MCP_TRANSPORT=stdio \
        python -m safety_engineer_docs_mcp.main

Run as the Fly.io container does:

    SAFETY_ENGINEER_DOCS_MCP_TRANSPORT=http \
        SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT=8080 \
        SAFETY_ENGINEER_DOCS_MCP_DOCS_CONTENT_ROOT=/app/content \
        python -m safety_engineer_docs_mcp.main
"""

from __future__ import annotations

import asyncio
import logging

from safety_engineer_docs_mcp.config import MCPDocsServerConfig
from safety_engineer_docs_mcp.content_indexer import ContentIndexer
from safety_engineer_docs_mcp.server import MCPDocsServer

__all__ = ["main"]

_log = logging.getLogger(__name__)


def main() -> None:
    """Boot the docs MCP server using environment-driven config.

    Pulled out of an ``if __name__ == "__main__"`` guard so it can be
    referenced as a console-script entry point or invoked from tests
    without spawning a subprocess.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    config = MCPDocsServerConfig()  # type: ignore[call-arg]  # pydantic-settings populates from env
    _log.info(
        "Booting docs MCP server (server_name=%s transport=%s content_root=%s)",
        config.server_name,
        config.transport,
        config.docs_content_root,
    )

    indexer = ContentIndexer(config.docs_content_root)
    count = indexer.reindex()
    _log.info("Indexed %d docs from %s", count, config.docs_content_root)

    server = MCPDocsServer(config, indexer)
    asyncio.run(server.run())


if __name__ == "__main__":  # pragma: no cover - CLI entry
    main()
