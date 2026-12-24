---
title: Docs over MCP
description: Run the Safety Engineer docs MCP server locally and point Claude Desktop, Cursor, Continue or your own MCP client at it.
---

The repository ships a [Model Context Protocol](https://modelcontextprotocol.io/)
(MCP) server that serves these docs, so you can search them and look up
taxonomy IDs from your editor or chat client. It reads the markdown in your
checkout at startup, so it is as current as your clone. The source is in
[`apps/docs-mcp/`](https://github.com/sahajiva/safety-engineer/tree/main/apps/docs-mcp);
it is an app, not a PyPI package.

:::caution[No hosted endpoint]
There is no public endpoint. Run the server from a clone, as below.
:::

## Get the server

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sahajiva/safety-engineer.git
cd safety-engineer
uv sync --frozen --directory apps/docs-mcp
```

There are two ways to connect:

- stdio: your client starts the server itself.
- HTTP: you start the server and clients connect to
  `http://127.0.0.1:8080/mcp/`. The server root returns 404.

To start the HTTP server:

```bash
SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST=127.0.0.1 \
  uv run --frozen --directory apps/docs-mcp python -m safety_engineer_docs_mcp.main
```

`curl http://127.0.0.1:8080/health` then returns `{"status":"ok"}`. The server
is read-only and has no authentication, so keep it on `127.0.0.1`.
`POST /webhook` with a valid GitHub signature reindexes the content on disk;
it is disabled unless a secret is set.

## Client setup

The server side of these snippets is tested; the client applications are not,
and their configuration formats change between releases. Check your client's
MCP documentation if one is not picked up.

### Claude Desktop

In Claude Desktop's settings, open **Developer** and click **Edit Config**.
Add an entry under `mcpServers` with the absolute path of your clone:

```json
{
  "mcpServers": {
    "safety-engineer-docs": {
      "command": "uv",
      "args": [
        "run",
        "--frozen",
        "--directory",
        "/absolute/path/to/safety-engineer/apps/docs-mcp",
        "python",
        "-m",
        "safety_engineer_docs_mcp.main"
      ],
      "env": { "SAFETY_ENGINEER_DOCS_MCP_TRANSPORT": "stdio" }
    }
  }
}
```

Restart Claude Desktop. If it cannot find `uv`, use the full path that
`which uv` prints.

### Cursor

With the HTTP server running, edit `.cursor/mcp.json` in your project (or
`~/.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "safety-engineer-docs": {
      "url": "http://127.0.0.1:8080/mcp/"
    }
  }
}
```

### Continue

With the HTTP server running, add it to your Continue configuration. The
JSON form is:

```json
{
  "experimental": {
    "modelContextProtocolServers": [
      {
        "transport": {
          "type": "streamable-http",
          "url": "http://127.0.0.1:8080/mcp/"
        }
      }
    ]
  }
}
```

Newer Continue releases configure MCP servers in YAML; use the same URL with
the `streamable-http` type.

### Your own client

This script uses the official Python SDK and works with `mcp` 1.24 or later,
including 2.x (`pip install "mcp>=1.24,<3"`):

```python
import asyncio

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    async with streamable_http_client("http://127.0.0.1:8080/mcp/") as streams:
        # mcp 1.x yields three values and 2.x two; the first two are the streams.
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()

            # List the resources the server exposes.
            resources = await session.list_resources()
            for resource in resources.resources:
                print(resource.uri, "-", resource.name)

            # Read a specific docs page.
            page = await session.read_resource(
                "docs://safety-engineer/concepts/taxonomy"
            )
            print(page.contents[0].text[:500])

            # Search the docs.
            result = await session.call_tool(
                "search", arguments={"query": "judge protocol"}
            )
            print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
```

## Resources and tools

Every docs page is a text resource at `docs://safety-engineer/<path>`, for
example `docs://safety-engineer/quickstart` or
`docs://safety-engineer/reference/taxonomy/l4-tool-calling`. `list_resources`
returns them all.

| Tool | Arguments | Returns |
|---|---|---|
| `search` | `query: str`, `limit: int = 10` | A JSON list of `{path, title, score, snippet}`, ranked by BM25. |
| `get_page` | `path: str` | The markdown of `docs://safety-engineer/<path>`. |

## Troubleshooting

- **The client cannot reach the server.** For HTTP, check that
  `curl http://127.0.0.1:8080/health` answers and that the URL ends in
  `/mcp/`. For stdio, run the configured command in a terminal and read the
  error.
- **The model never uses the server.** Ask for it by name, for example
  *"Use the `safety-engineer-docs` MCP server to look up taxonomy ID A01."*
- **Anything else.** Open an issue on the
  [GitHub tracker](https://github.com/sahajiva/safety-engineer/issues) with
  the client, its version and the exact error.

To evaluate an agent that speaks MCP, see [adapters-mcp](/reference/adapters-mcp/).
