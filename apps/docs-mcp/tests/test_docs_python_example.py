# SPDX-License-Identifier: Apache-2.0

"""The Python client on the "Connect via MCP" page runs, on mcp 1.x and 2.x.

The page's script is executed as written, with only the host swapped for a
local server built from the same ASGI app the deployment serves.
"""

from __future__ import annotations

import asyncio
import re
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import pytest

from safety_engineer_docs_mcp import (
    BM25Search,
    ContentIndexer,
    MCPDocsServer,
    MCPDocsServerConfig,
)

ServeAsgi = Callable[[object, int], AbstractAsyncContextManager[None]]

_CONTENT_ROOT = Path(__file__).resolve().parents[3] / "apps/docs-site/src/content/docs"
_DOCUMENTED_HOST = "http://127.0.0.1:8080"


def _example() -> str:
    page = (_CONTENT_ROOT / "community/connect-via-mcp.md").read_text(encoding="utf-8")
    (source,) = re.findall(r"^```python\n(.*?)^```", page, re.DOTALL | re.MULTILINE)
    return source


@pytest.mark.integration
def test_python_client_example_runs(serve_asgi: ServeAsgi, free_port: int) -> None:
    source = _example()
    assert _DOCUMENTED_HOST in source
    source = source.replace(_DOCUMENTED_HOST, f"http://127.0.0.1:{free_port}")

    indexer = ContentIndexer(_CONTENT_ROOT)
    indexer.reindex()
    server = MCPDocsServer(
        MCPDocsServerConfig(docs_content_root=_CONTENT_ROOT, transport="http"),
        indexer,
        search=BM25Search(indexer),
    )

    async def scenario() -> tuple[int | None, str, str]:
        async with serve_asgi(server.build_asgi_app(), free_port):
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                source,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                async with asyncio.timeout(30):
                    out, err = await process.communicate()
            finally:
                if process.returncode is None:
                    process.kill()
        return process.returncode, out.decode(), err.decode()

    code, out, err = asyncio.run(scenario())

    assert code == 0, err
    assert "docs://safety-engineer/concepts/taxonomy" in out
