---
title: docs-mcp
description: The MCP server that serves Safety Engineer's docs pages, run from a clone of the repository.
sidebar:
  order: 9
  badge:
    text: Not deployed
    variant: caution
---

:::caution[Not deployed]
There is no hosted endpoint. [Connect via MCP](/community/connect-via-mcp/)
shows how to run the server locally.
:::

## Purpose

A standalone Python MCP server that exposes the docs site's content as MCP
resources plus `search` and `get_page` tools. It reads the markdown from the
docs content tree at startup.

This is an **app**, not a library, and is not intended for PyPI. The source is
under [`apps/docs-mcp/`](https://github.com/sahajiva/safety-engineer/tree/main/apps/docs-mcp).

## Connection

Use stdio (your client starts the server), or run the HTTP transport and
connect to `http://127.0.0.1:8080/mcp/`.

## Resources

```
docs://safety-engineer/<path>
```

Examples:

- `docs://safety-engineer/quickstart`: the quickstart
- `docs://safety-engineer/concepts/taxonomy`: the taxonomy walkthrough
- `docs://safety-engineer/reference/core`: the [core reference](/reference/core/)

Each resource returns the page's markdown as a text resource.

## Tools

### `search(query: str, limit: int = 10)`

BM25 keyword search over the docs content. Returns a JSON list of objects with
`path`, `title`, `score` and `snippet`.

### `get_page(path: str)`

Returns the markdown content of one page, for clients that prefer tools over
resources.

## Operations

| Concern | How |
|---|---|
| Refresh | `POST /webhook` with a valid GitHub signature reindexes the content on disk. Disabled unless a secret is set. |
| Health | `GET /health` returns `{"status": "ok"}`. |
| Auth | None. Read-only. Do not expose a local server to a network you do not trust. |
| Hosting | Not decided. |

## See also

- [Connect via MCP](/community/connect-via-mcp/): per-client setup
- [`adapters-mcp`](/reference/adapters-mcp/): the MCP eval server for evaluating agents
