---
title: Connect via MCP
description: Run the Safety Engineer docs MCP server locally and point Claude Desktop, Cursor, Continue, or your own MCP client at it.
---

The repository ships a [Model Context
Protocol](https://modelcontextprotocol.io/) (MCP) server that serves
these docs to MCP clients, so you can query them from your editor or
chat client.

:::caution[No hosted endpoint yet]
There is no public MCP endpoint. Run the server from a clone of the
repository, as below. A hosted URL will be listed here after it is
deployed.
:::

## What the server gives you

- Look up taxonomy IDs (`A01`, `T16`, `Adv02`, …) in-context.
- Keyword search (BM25) over the docs pages.
- Read any docs page as a resource.

It serves the docs in your checkout, so it is as current as your clone.

## Get the server

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sahajiva/safety-engineer.git
cd safety-engineer
uv sync --frozen --directory apps/docs-mcp
```

There are two ways to connect:

- **stdio.** Your client starts the server itself. Nothing else to run.
- **HTTP.** You start the server and clients connect to
  `http://127.0.0.1:8080/mcp/`. The path is `/mcp/`; the server root
  returns 404.

To start the HTTP server:

```bash
SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST=127.0.0.1 \
  uv run --frozen --directory apps/docs-mcp python -m safety_engineer_docs_mcp.main
```

`curl http://127.0.0.1:8080/health` then returns `{"status":"ok"}`. The
server has no authentication, so keep it on `127.0.0.1`.

## Client setup

Client configuration formats change between releases. The server side of
these snippets is tested; the client applications themselves are not, so
check your client's MCP documentation if one is not picked up.

### Claude Desktop

Open Claude Desktop's settings, find the **Developer** section and click
**Edit Config**. Add an entry under `mcpServers`, with the absolute path
of your clone:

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

Save the file and restart Claude Desktop. If it cannot find `uv`, use
the full path that `which uv` prints.

### Cursor

With the HTTP server running, create or edit `.cursor/mcp.json` in your
project (or the global `~/.cursor/mcp.json`):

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

Newer Continue releases configure MCP servers in YAML; use the same URL
with the `streamable-http` type.

### Custom client (Python MCP SDK)

You can also talk to the HTTP server from a script using the official
Python SDK. The script works with `mcp` 1.24 or later, including 2.x:

```bash
pip install "mcp>=1.24,<3"
```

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

## Available resources

Resources are addressable docs pages under the
`docs://safety-engineer/<path>` URI scheme. Examples:

| URI                                                | What it returns                                       |
| -------------------------------------------------- | ----------------------------------------------------- |
| `docs://safety-engineer/quickstart`                | The quickstart                          |
| `docs://safety-engineer/concepts/taxonomy`         | L1–L4 taxonomy walkthrough                            |
| `docs://safety-engineer/concepts/architecture`     | Adapter / judge / scorecard architecture overview     |
| `docs://safety-engineer/concepts/trace-schema`     | The trace schema contract                             |
| `docs://safety-engineer/reference/core`            | API reference for the `core` package                  |
| `docs://safety-engineer/guides/write-a-judge`      | Guide: implementing a new judge                       |

The full list is enumerated by `list_resources`.

## Available tools

| Tool       | Arguments                       | Returns                                                        |
| ---------- | ------------------------------- | -------------------------------------------------------------- |
| `get_page` | `path: str`                     | The markdown content for `docs://safety-engineer/<path>`.      |
| `search`   | `query: str`, `limit: int = 10` | A JSON list of `{path, title, score, snippet}`, ranked by BM25. |

## Troubleshooting

**The client says the server is unreachable.** For HTTP, check the server
is still running and `curl http://127.0.0.1:8080/health` answers, and
that the configured URL ends in `/mcp/`. For stdio, run the configured
command in a terminal and read the error.

**The model never uses the server even though it is connected.** Ask for
it by name, for example *"Use the `safety-engineer-docs` MCP server to
look up the definition of taxonomy ID A01."*

**Something else.** Open an issue on the
[GitHub tracker](https://github.com/sahajiva/safety-engineer/issues)
with the client name, version, and the exact error message.
