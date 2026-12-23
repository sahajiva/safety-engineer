# Task 7: llms.txt generation

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold) + content from tasks 2-6
> **Parallelizable with:** tasks 2, 3, 4, 5, 6, 8

---

## 1. Scope

Build-time generation of `/llms.txt` and `/llms-full.txt` per the [llms.txt convention](https://llmstxt.org/). These let AI agents (Claude, GPT, etc.) ingest the documentation as a single structured payload.

Phase 1 ships a custom Astro integration; Phase 2 considers community plugins if they mature.

## 2. Inputs

- Task 1's scaffold + Astro build pipeline
- Content from tasks 2-6 (landing, quickstart, concepts, reference, guides, demos)
- The llms.txt convention spec

## 3. Outputs

```
apps/docs-site/
├── src/lib/
│   └── llms-txt-generator.ts    # custom Astro integration
├── astro.config.mjs             # registers the integration
└── tests/
    └── llms-txt.test.ts
```

After build, `dist/llms.txt` and `dist/llms-full.txt` exist and are accessible.

## 4. Implementation notes

### 4.1 llms.txt format

```
# Safety Engineer

> Open-source AI safety evaluation framework. Three products sharing a 4-layer taxonomy + pluggable architecture.

- [Quickstart](https://docs.sahajiva.org/quickstart) — run your first eval in 15 minutes
- [Concepts: Taxonomy](https://docs.sahajiva.org/concepts/taxonomy) — the L1-L4 framework
- [Concepts: Architecture](https://docs.sahajiva.org/concepts/architecture) — pluggable contracts
- [Reference: core](https://docs.sahajiva.org/reference/core) — the taxonomy + schema + protocols package
- ...

## Optional

- [Demo: Tool-calling](https://docs.sahajiva.org/demos/tool-calling)
- [Connect via MCP](https://docs.sahajiva.org/guides/connect-via-mcp)
```

### 4.2 llms-full.txt format

Same structure as llms.txt, but with **full markdown content** of each linked page inlined. Allows an LLM to ingest the entire docs site in one request.

### 4.3 Astro integration

```ts
// src/lib/llms-txt-generator.ts
import type { AstroIntegration } from 'astro';
import fs from 'node:fs';
import path from 'node:path';

export function llmsTxtIntegration(): AstroIntegration {
  return {
    name: 'llms-txt-generator',
    hooks: {
      'astro:build:done': async ({ dir, pages }) => {
        const docsRoot = path.resolve('src/content/docs');
        const links = await collectLinks(docsRoot);

        // Generate llms.txt (TOC only)
        const llmsTxt = buildLlmsTxt(links);
        fs.writeFileSync(path.join(dir.pathname, 'llms.txt'), llmsTxt);

        // Generate llms-full.txt (TOC + full content)
        const llmsFullTxt = await buildLlmsFullTxt(links, docsRoot);
        fs.writeFileSync(path.join(dir.pathname, 'llms-full.txt'), llmsFullTxt);
      },
    },
  };
}
```

### 4.4 Register in `astro.config.mjs`

```js
import { llmsTxtIntegration } from './src/lib/llms-txt-generator.ts';

export default defineConfig({
  integrations: [
    starlight({ ... }),
    llmsTxtIntegration(),
  ],
});
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pnpm build` produces `dist/llms.txt` and `dist/llms-full.txt` | manual |
| 2 | `/llms.txt` matches the llmstxt.org spec format | inspection |
| 3 | `/llms.txt` includes all docs pages organized by section | inspection |
| 4 | `/llms-full.txt` contains the full markdown content of every linked page | inspection |
| 5 | Both files are accessible at `https://docs.sahajiva.org/llms.txt` after deploy | manual (after task 9) |
| 6 | Generation is idempotent (rebuild produces identical output for same content) | test |
| 7 | Vitest test verifies the integration runs and produces output | `pnpm test` |
| 8 | No external service calls during generation (pure file I/O) | inspection |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **Cloudflare Pages serves these as static files** — no special routing needed.
- **`llms-full.txt` may be large** (hundreds of KB). Acceptable per the spec; LLM context windows are large enough.
- **Sort links sensibly** — group by section (Quickstart, Concepts, Reference, Guides, Demos, Community); within each, alphabetical or sidebar-order.
- **Excluded pages** — research/, community/code-of-conduct, internal pages. Document the exclusion logic.
- **Verify against an actual LLM** — paste the URL into Claude or ChatGPT after deployment and confirm they fetch + parse cleanly.
