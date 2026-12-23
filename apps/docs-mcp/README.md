# safety-engineer-docs-mcp

> Python MCP server that serves the Safety Engineer documentation
> as [Model Context Protocol](https://modelcontextprotocol.io/)
> resources and tools.
>
> **Not deployed yet.** There is no hosted endpoint; run it from a clone.
> The intended host is `mcp.sahajiva.org` (domain registered; nothing is served there yet).
> End-user guide: [Connect via MCP](../docs-site/src/content/docs/community/connect-via-mcp.md).

---

## 1. Purpose

The docs MCP server is a small standalone Python service that exposes
the markdown content shipped under `apps/docs-site/` as MCP resources
and tools. Any MCP-speaking client -- Claude Desktop, Cursor, Continue,
or your own SDK script -- can connect to it and look up taxonomy IDs,
read reference pages, or run BM25 keyword search across the docs
without leaving the chat or editor.

## 2. Connect your MCP client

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

### Client configuration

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

A config-snippet test (`tests/test_config_snippets.py`) checks the snippets
here and on the Connect via MCP page parse and use the same endpoint.

## 3. Resources

Resources are addressable docs pages under the
`docs://safety-engineer/<path>` URI scheme. Examples:

| URI                                                | Returns                                       |
| -------------------------------------------------- | --------------------------------------------- |
| `docs://safety-engineer/quickstart`                | AgentFirewall quickstart                      |
| `docs://safety-engineer/concepts/taxonomy`         | L1-L4 taxonomy walkthrough                    |
| `docs://safety-engineer/concepts/architecture`     | Adapter / judge / scorecard architecture      |
| `docs://safety-engineer/reference/core`            | API reference for the `core` package          |
| `docs://safety-engineer/guides/write-a-judge`      | Guide: implementing a new judge               |

The full list is enumerated by `list_resources`.

## 4. Tools

| Tool       | Arguments                            | Returns                                                                                                  |
| ---------- | ------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| `get_page` | `path: str`                          | The full markdown content for `docs://safety-engineer/<path>` as a single text block.                    |
| `search`   | `query: str`, `limit: int = 10`      | JSON array of `{path, title, score, snippet}` objects ranked by BM25 score (highest first).              |

Both tools return MCP `TextContent`. The `search` payload is JSON so
clients that prefer tools over resources still get structured results.

## 5. Local development

The app is a standalone uv project (it is intentionally **not** a
member of the repo-root uv workspace -- apps own their own lockfile so
a deployment image's resolution is never coupled to a publishable
package's resolution). The framework dependencies resolve from
on-disk workspace paths via `[tool.uv.sources]` in `pyproject.toml`,
so a fresh checkout can `uv sync` without hitting PyPI for the
pre-release alphas.

### First-time setup

```bash
cd apps/docs-mcp
uv sync --frozen
```

### Run the server locally

```bash
# stdio transport -- what an MCP client
# spawns when they run a server as a subprocess.
SAFETY_ENGINEER_DOCS_MCP_TRANSPORT=stdio \
  uv run python -m safety_engineer_docs_mcp.main

# http transport. The default bind address is 0.0.0.0, so set the
# host to keep an unauthenticated server local.
SAFETY_ENGINEER_DOCS_MCP_TRANSPORT=http \
SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST=127.0.0.1 \
SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT=8080 \
  uv run python -m safety_engineer_docs_mcp.main
```

The HTTP transport mounts three routes on the configured host/port:

- `POST /mcp/` -- Streamable HTTP MCP endpoint (what clients connect to).
- `GET /health` -- liveness probe that returns `{"status": "ok"}`.
- `POST /webhook` -- GitHub refresh webhook. Disabled (403) unless
  `SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET` is set.

### Configuration

`MCPDocsServerConfig` reads environment variables prefixed
`SAFETY_ENGINEER_DOCS_MCP_`. See
[`src/safety_engineer_docs_mcp/config.py`](src/safety_engineer_docs_mcp/config.py)
for the field list and defaults; the most common overrides:

| Env var                                              | Default                                  | Purpose                                                       |
| ---------------------------------------------------- | ---------------------------------------- | ------------------------------------------------------------- |
| `SAFETY_ENGINEER_DOCS_MCP_TRANSPORT`                 | `http`                                   | `http` (production) or `stdio` (local subprocess).            |
| `SAFETY_ENGINEER_DOCS_MCP_HTTP_HOST`                 | `0.0.0.0`                                | Bind address for the HTTP transport.                          |
| `SAFETY_ENGINEER_DOCS_MCP_HTTP_PORT`                 | `8080`                                   | Bind port for the HTTP transport.                             |
| `SAFETY_ENGINEER_DOCS_MCP_DOCS_CONTENT_ROOT`         | `../docs-site/src/content/docs`          | Path to the markdown content tree the indexer reads.          |
| `SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET`    | unset                                    | GitHub webhook HMAC secret; webhook returns 403 when unset.   |

### Run the tests

```bash
uv run pytest -q                          # unit + integration
uv run pytest -q -m e2e                   # end-to-end (in-process server)
uv run pyright src/                       # strict type-check
uv run ruff check src/ tests/             # lint
```

## 6. Deployment

### Run it in a container

The `Dockerfile` is host-neutral. Build from the repository root, because it
copies sibling packages and the docs content:

```bash
docker build -f apps/docs-mcp/Dockerfile -t safety-engineer-docs-mcp .
docker run --rm -p 8080:8080 safety-engineer-docs-mcp
curl http://127.0.0.1:8080/health          # {"status":"ok"}
```

The MCP endpoint is `http://<host>:8080/mcp/`. The image carries a copy of the
docs content from build time and indexes it at startup; rebuild the image to
publish new docs. Set `SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET` to
enable `/webhook`. The server has no authentication of its own, so put it
behind whatever access control the host provides if it is not meant to be open.

### Status

The server has not been deployed. The hosting provider and domain are not
decided. `Dockerfile`, `fly.toml` and [`deploy/README.md`](deploy/README.md)
are a draft for one option, and the `deploy-docs-mcp.yml` workflow runs only
when started by hand.

## 7. Architecture

The app uses two things from this repository and the SDK:

- [`safety-engineer-core`](../../packages/core/) -- the config base class
  (`Settings`) and error hierarchy (`ConfigError`).
- The official [`mcp`](https://github.com/modelcontextprotocol/python-sdk)
  Python SDK for the wire protocol (`Server`, `StreamableHTTPSessionManager`,
  `Tool`, `Resource`, `TextContent`).

One process: a `ContentIndexer` walks the docs content tree at startup, a
`BM25Search` indexes it, an `MCPDocsServer` wires both to the SDK, and a
Starlette app exposes `/mcp/`, `/health` and `/webhook`. A signed GitHub
webhook triggers a reindex of the content on disk.

## 8. License + DCO

Apache License 2.0. See [`LICENSE`](LICENSE).

Contributions require a Developer Certificate of Origin sign-off
(`git commit -s`); see the repo-root `CONTRIBUTING.md` for the full
contributor workflow.
