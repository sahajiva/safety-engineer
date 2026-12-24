# apps/docs-mcp — Overview

> **App:** `apps/docs-mcp/` — Python MCP server serving the docs content
> **Deploys to:** `mcp.sahajiva.org` via Fly.io
> **Status:** Phase 1
> **Stack:** Python via uv workspace; `mcp` Python SDK; built using patterns from `sahajiva-safety-toolkit-adapters-mcp`
> **Companion docs:** `2026-05-14-tech-stack.md` §4.3, §4.4 (hosting), `2026-05-14-phase-1.md` §3.11, `components/adapters-mcp/overview.md`

---

## 1. Purpose

A small standalone Python MCP server that exposes the docs site's content as MCP resources + a search tool. Reads markdown from the docs site's content tree at startup; refreshes hourly via a GitHub webhook. Deployed to Fly.io.

**Why ship this in Phase 1:**
- **Dogfooding.** Demonstrates the MCP server patterns we recommend for any MCP-server author.
- **Brand signal.** An AI safety eval framework that *ships its own MCP server* signals that we know the patterns we evangelize.
- **Credibility for the docs MCP claim.** The "Powered by safety-toolkit — try via MCP" footer on the docs site only works if the MCP endpoint is real.

Per `tech-stack.md` §4.3: "The docs MCP server is itself open-source code in the public repo and demonstrates the patterns we recommend for any MCP server author. It's both useful and a credibility signal that we ship the patterns we evangelize."

## 2. User-facing surface

MCP clients (Claude Desktop, Cursor, Continue, any MCP-speaking client) connect to `mcp.sahajiva.org` and get:

### Resources

```
docs://safety-toolkit/<path>
```

For example:
- `docs://safety-toolkit/quickstart` → quickstart content
- `docs://safety-toolkit/concepts/taxonomy` → taxonomy walkthrough
- `docs://safety-toolkit/reference/core` → core API reference

Each resource returns the markdown content as a text resource. Clients render it natively.

### Tool: `search`

```python
search(query: str, limit: int = 10) -> list[SearchResult]
```

Searches docs content by keyword (Pagefind-backed or simple BM25 — TBD in task spec). Returns matches with `path`, `title`, `snippet`.

### Tool: `get_page`

```python
get_page(path: str) -> str
```

Convenience tool: returns the markdown content of a specific page. Same as fetching the resource, but as a tool call (some clients prefer tools over resources).

## 3. Repo layout

```
apps/docs-mcp/
├── pyproject.toml                 # depends on sahajiva-safety-toolkit-adapters-mcp + mcp SDK
├── README.md
├── src/safety_toolkit_docs_mcp/
│   ├── __init__.py
│   ├── server.py                  # the MCP server class
│   ├── content_indexer.py         # reads markdown from docs site at startup + on refresh
│   ├── search.py                  # search tool implementation
│   ├── config.py                  # MCPDocsServerConfig (extends core.Settings)
│   ├── webhook.py                 # GitHub webhook handler for content refresh
│   └── main.py                    # entry point
├── tests/
│   ├── test_server.py
│   ├── test_indexer.py
│   ├── test_search.py
│   ├── test_webhook.py
│   └── fixtures/
│       └── sample_docs/           # mini docs tree for testing
├── fly.toml                       # Fly.io deployment config
├── Dockerfile                     # Python 3.12-slim base
└── deploy/
    ├── README.md                  # deployment guide
    └── setup-fly.sh               # initial Fly setup script
```

## 4. Dependencies

- `sahajiva-safety-toolkit-core>=0.1.0` (for config + error hierarchy)
- `sahajiva-safety-toolkit-adapters-mcp>=0.1.0` (we use its server primitives as the foundation)
- `mcp>=1.0` (transitive via adapters-mcp, but pinned here for clarity)
- `pydantic-settings>=2.0` (config)
- `httpx>=0.27` (for webhook handling)
- Dev: `pytest`, `pytest-asyncio`

## 5. Tests

| Category | What it covers |
|---|---|
| Indexer | Loads markdown from a sample docs tree; produces correct resource paths |
| Server | MCP client (using `mcp` Python SDK in test mode) connects, lists resources, gets a resource, calls `search` |
| Search | Search returns expected results for known queries against fixture content |
| Webhook | GitHub webhook handler validates signature; triggers re-index; rejects invalid payloads |
| End-to-end | Spin up server in tests; real `mcp` Python client connects + interacts |

Coverage target: ≥85%.

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Resources for all docs pages; `search` + `get_page` tools; GitHub webhook for hourly refresh; deployed to Fly.io |
| Phase 2 | Auth (API key or OAuth for higher rate limits); rate limiting per client; usage analytics |
| Phase 5 | Multi-modal content (image previews from docs that include diagrams) |

## 7. Taxonomy interaction (L1–L4)

The docs MCP server is **content-serving infrastructure** — it doesn't reason about the taxonomy programmatically. Its taxonomy interaction is:
- Resources include the taxonomy markdown files at `docs://safety-toolkit/concepts/taxonomy`
- Search hits over taxonomy content surface correctly
- Code examples in served docs reference `core.taxonomy` symbols

That's it. The detection / scoring layer is in `evaluators-adversarial` + `judges-rule`; this server just serves the docs.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-app-scaffold.md` | `pyproject.toml`, src layout, `MCPDocsServerConfig`, skeleton server using `sahajiva-safety-toolkit-adapters-mcp` primitives | core, adapters-mcp ≥0.1.0-rc1 | 1.5h |
| 2 | `02-content-indexer.md` | `content_indexer.py` reads markdown from `apps/docs-site/src/content/docs/` at startup + on refresh; produces in-memory resource map | task 1 | 2h |
| 3 | `03-server-resources.md` | MCP server exposes content as `docs://safety-toolkit/<path>` resources; `get_page` tool | tasks 1, 2 | 2h |
| 4 | `04-search-tool.md` | `search` tool with BM25 ranking (or Pagefind-backed if practical); returns SearchResult list | tasks 1, 2 | 2.5h |
| 5 | `05-webhook-refresh.md` | GitHub webhook endpoint for content refresh; signature verification; triggers re-index | tasks 1, 2 | 2h |
| 6 | `06-fly-deploy.md` | `Dockerfile`, `fly.toml`, deploy script; CI deploys on merge to main; custom domain `mcp.sahajiva.org` | tasks 1-5; needs Fly.io account + domain | 2h |
| 7 | `07-readme-and-tests.md` | README with "connect Claude Desktop to mcp.sahajiva.org" guide; final end-to-end test | tasks 1-6 | 1.5h |

Total: 7 tasks, ~13h. Mostly sequential.

## 9. Acceptance criteria for the app as a whole

1. All 7 task PRs merged
2. Deployed to `mcp.sahajiva.org`
3. Claude Desktop + Cursor + Continue all successfully connect and can call `search` + `get_page` (smoke test documented in README)
4. Content refresh on docs commit (via webhook) works within 5 minutes
5. Server stays up under normal traffic (uptime monitoring shows >99% over 30 days post-launch)
6. Coverage ≥85%
7. README has a clear "connect your MCP client" guide
8. Docs site footer "Powered by safety-toolkit — try via MCP" link points to a working setup guide that points to a working server
9. No in-scope TODOs

## 10. Coordination concerns

- **Sequencing with `apps/docs-site`.** Docs site footer says "try via MCP" → that link is honest only if this server is up. Deploy this BEFORE docs site goes live.
- **Domain dependency.** `mcp.sahajiva.org` requires the domain to be registered (same as `docs.sahajiva.org`). One-time setup.
- **Content sync model.** Polling-vs-webhook: chose webhook for freshness, polling fallback if webhook fails. Document the failure mode.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Python (not Node) MCP server | Yes | Dogfoods our own Python framework; demonstrates that MCP servers can be Python (most are Node) |
| Built on `sahajiva-safety-toolkit-adapters-mcp` primitives | Yes | If we can't build our own docs MCP server using our own framework's MCP primitives, the framework's API is wrong — this is the acid test |
| Fly.io for hosting | Yes | Per tech-stack.md §4.4; Python-friendly, simple deploys, ~$5-10/mo for our scale |
| GitHub webhook for content refresh | Yes | Lower latency than polling; falls back to startup re-index if webhook fails |
| In-memory content cache | Yes (Phase 1) | ~100 markdown files is trivially small; SQLite / Redis is overkill |
| Public (no auth) in Phase 1 | Yes | Docs MCP is read-only and public anyway; auth adds complexity for negative gain |
| Three MCP tools: `search`, `get_page`, plus resources | Yes | Some clients prefer tools, some prefer resources; ship both |
| BM25 / Pagefind search (not LLM-based RAG) | Yes (Phase 1) | Cheap, fast, no LLM bill, no hallucination; AI search can be added Phase 2+ |
