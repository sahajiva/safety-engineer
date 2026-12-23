# Task 8: MCP footer + research pages

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold); needs `apps/docs-mcp` operational for footer link to be honest
> **Parallelizable with:** tasks 2-7

---

## 1. Scope

`MCPFooter.astro` component on every page + `/community/connect-via-mcp` setup guide + `/research/paper` page (arXiv link + abstract).

The "Powered by safety-engineer — try the docs over MCP" footer is the on-brand credibility signal that turns docs visitors into MCP-curious users.

## 2. Inputs

- Task 1's scaffold
- `apps/docs-mcp` (deployed to `mcp.sahajiva.org` — coordinated)
- `apps/docs-mcp/README.md` (source for the connect-via-mcp content)
- Taxonomy paper draft (arXiv abstract; pending Phase 1 paper submission)

## 3. Outputs

```
apps/docs-site/
├── src/components/
│   └── MCPFooter.astro          # global footer component
├── src/content/docs/community/
│   └── connect-via-mcp.md       # full setup guide for MCP clients
└── src/content/docs/research/
    └── paper.md                 # arXiv link + abstract + bibtex
```

## 4. Implementation notes

### 4.1 `MCPFooter.astro`

The override must **wrap** Starlight's default Footer rather than replace
it, otherwise content pages lose pagination links, the "Edit this page"
link, and the last-updated timestamp. The default Footer's `Pagination`
child destructures `Astro.props.pagination` directly — and `template:
splash` pages and 404 routes don't pass a `pagination` prop, so naively
rendering `<Default {...Astro.props} />` everywhere crashes the build
with `Cannot destructure property 'prev' of 'pagination' as it is
undefined`. The fix is a truthy guard on `Astro.props.pagination`
(not a destructure-with-default — that's what crashed; see bd issue se-6i6).

```astro
---
// src/components/MCPFooter.astro
import Default from '@astrojs/starlight/components/Footer.astro';
---

{Astro.props.pagination && <Default {...Astro.props} />}

<footer class="mcp-footer">
  <p>
    Powered by <strong>safety-engineer</strong> —
    <a href="/community/connect-via-mcp/">try these docs over MCP</a>
    (works with Claude Desktop, Cursor, Continue, and any MCP-speaking client at
    <code>mcp.sahajiva.org</code>).
  </p>
</footer>

<style>
  .mcp-footer {
    margin-top: 2rem;
    padding: 1rem;
    border-top: 1px solid var(--sl-color-gray-5);
    text-align: center;
    font-size: var(--sl-text-sm);
    color: var(--sl-color-gray-3);
  }
  .mcp-footer code {
    font-size: 0.95em;
  }
</style>
```

Notes:
- **Spread `Astro.props`** (not just `pagination`) when delegating to
  `Default` — it also reads `entry`, `lastUpdated`, `dir`, etc.
- On splash + 404 routes the guard short-circuits and only the MCP
  banner renders. Content pages get the full default footer (pagination
  + edit-link + last-updated) followed by the MCP banner.

Integrated globally via Starlight's `components` override in `astro.config.mjs`:

```js
starlight({
  components: {
    Footer: './src/components/MCPFooter.astro',
  },
})
```

### 4.2 `connect-via-mcp.md`

Full setup guide. Sections:
- What is MCP?
- Why connect to `mcp.sahajiva.org`?
- Client setup snippets:
  - **Claude Desktop** — config file path + JSON snippet
  - **Cursor** — `.cursor/mcp.json` snippet
  - **Continue** — config snippet
  - **Custom client** — using the `mcp` Python SDK
- Available resources: `docs://safety-engineer/<path>`
- Available tools: `get_page`, `search`
- Troubleshooting

### 4.3 `paper.md`

Sections:
- Paper title + authors
- arXiv link (placeholder until paper is submitted)
- Abstract
- BibTeX citation
- Link to GitHub repo
- "Reproduce our results" section pointing to seed scenarios

For Phase 1, this page exists with the paper draft's abstract; live arXiv link added at launch when the paper goes live.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `MCPFooter.astro` renders on every Starlight page | manual via `pnpm dev` |
| 2 | Footer link points to `/community/connect-via-mcp` and works | manual |
| 3 | `connect-via-mcp.md` has copy-paste-correct config for at least 3 clients | manual (test against 1) |
| 4 | `research/paper.md` exists with abstract + (placeholder) arXiv link + BibTeX | inspection |
| 5 | All client config JSON snippets are valid JSON | manual JSON parse |
| 6 | The footer's MCP URL is `mcp.sahajiva.org` (correct domain) | inspection |
| 7 | When MCP server is deployed, the footer link → guide → working connection works end-to-end | manual smoke (after docs-mcp task 6) |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **The footer is on every page.** If the MCP URL is wrong, every page is broken. Triple-check.
- **`connect-via-mcp.md` content overlaps with `apps/docs-mcp/README.md`** — that's OK; the README is the canonical source for developers; this page is the canonical source for users. Keep them in sync (add a CI check in Phase 2 if drift is a problem).
- **The paper page is initially a placeholder.** Replace with live arXiv link when submission lands. Document the update in launch coordination.
- **BibTeX entry** should match the paper's authoring style; coordinate with paper authors.
