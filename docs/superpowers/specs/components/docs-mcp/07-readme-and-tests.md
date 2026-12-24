# Task 7: README + end-to-end smoke test

> **App:** `apps/docs-mcp/`
> **Status:** Phase 1 task — last
> **Dependencies:** tasks 1-6 (all)
> **Parallelizable with:** none

---

## 1. Scope

Comprehensive README + end-to-end test that exercises the deployed server. README focuses on "connect your MCP client to mcp.sahajiva.org" — the main user-facing instruction.

This task closes the loop on the Phase 1 exit-criterion-7 ("docs MCP server live at mcp.sahajiva.org; connectable from Claude Desktop / Cursor").

## 2. Inputs

- Tasks 1-6 (all source + deployment)
- `2026-05-14-conventions.md` §7.1

## 3. Outputs

```
apps/docs-mcp/
├── README.md                    # final
└── tests/
    └── test_e2e.py              # end-to-end via mcp client SDK
```

## 4. Implementation notes

### 4.1 README

Required sections:
1. Purpose (one paragraph)
2. **"Connect your MCP client" guide:**
   - Claude Desktop config snippet
   - Cursor config snippet
   - Continue config snippet
3. Available resources (`docs://safety-toolkit/<path>`)
4. Available tools (`get_page`, `search`)
5. Local development (run the server locally with `uv run python -m safety_toolkit_docs_mcp.main`)
6. Deployment (link to `deploy/README.md`)
7. Architecture (one-paragraph: how this app uses `sahajiva-safety-toolkit-adapters-mcp` as a foundation)
8. License + DCO

### 4.2 Connect snippets

```json
// Claude Desktop config (~/Library/Application Support/Claude/claude_desktop_config.json)
{
  "mcpServers": {
    "safety-toolkit-docs": {
      "url": "https://mcp.sahajiva.org/sse"
    }
  }
}
```

```json
// Cursor config (.cursor/mcp.json)
{
  "mcpServers": {
    "safety-toolkit-docs": {
      "url": "https://mcp.sahajiva.org/sse"
    }
  }
}
```

### 4.3 End-to-end test

```python
@pytest.mark.e2e
async def test_e2e_against_local_server():
    """Spin up the server locally; connect via MCP client SDK; verify functionality."""
    # 1. Start MCPDocsServer on a free port
    # 2. Connect with mcp.client SDK
    # 3. list_resources → assert at least 10 resources returned
    # 4. read_resource("docs://safety-toolkit/quickstart") → assert content
    # 5. call_tool("search", {"query": "taxonomy"}) → assert results returned
    # 6. call_tool("get_page", {"path": "concepts/taxonomy"}) → assert content
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | README has all 8 required sections | inspection |
| 2 | Claude Desktop / Cursor / Continue config snippets are copy-paste-valid | manual test (paste into one client; verify connection) |
| 3 | E2E test passes against local server (CI with `-m e2e`) | `pytest -m e2e` |
| 4 | E2E test passes against deployed `mcp.sahajiva.org` (manual; tracked in PR description) | manual |
| 5 | Claude Desktop successfully connects to `mcp.sahajiva.org` after deployment | manual smoke test (documented in PR description) |
| 6 | At least one MCP client (Claude Desktop OR Cursor) can call `search` and `get_page` against the deployed server | manual smoke |
| 7 | Overall app test coverage ≥80% (deployment code is harder to cover) | `pytest --cov` |
| 8 | No in-scope TODOs in apps/docs-mcp/src | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met. **The deployed-and-connectable verification IS Phase 1 exit-criterion-7.**

## 7. Time estimate

1.5 hours.

## 8. Notes / gotchas

- **`@pytest.mark.e2e` opt-in.** CI runs on PR merge to main; PR-time CI skips.
- **Test against deployed server is manual** — automating it requires Claude Desktop / Cursor in CI, which isn't feasible. Document the manual test in the PR.
- **Connect snippets must be correct.** A wrong URL or wrong JSON shape means users hit "doesn't work" — worst-case launch impression.
- **Health endpoint** is useful for uptime monitoring (per overview §9). Document its existence in README.
