# apps/docs-site — Overview

> **App:** `apps/docs-site/` — Astro Starlight site
> **Deploys to:** `docs.sahajiva.org` via Cloudflare Pages
> **Status:** Phase 1
> **Stack:** TypeScript via pnpm workspace; Astro + Starlight + Pagefind
> **Companion docs:** `2026-05-14-tech-stack.md` §4.3 (docs site framework), `2026-05-14-phase-1.md` §3.10, `2026-05-14-conventions.md` §4 (TS layout)

---

## 1. Purpose

The public documentation site at `docs.sahajiva.org`. Astro Starlight, self-deployed, Pagefind static search. Auto-generated `llms.txt` + `llms-full.txt` for LLM ingestion. Links to a separate Python MCP server (`apps/docs-mcp`) for clients like Claude Desktop, Cursor, Continue to query the docs over MCP.

The site is the primary discovery surface for the framework. It MUST work end-to-end before Phase 1 launch — a broken docs site at release badly hurts an OSS project.

Per `tech-stack.md` §4.3, AI features beyond `llms.txt` (interactive AI chat, MCP server) live in the separate `apps/docs-mcp` deliverable; Starlight itself stays lean.

## 2. User-facing surface (what visitors see)

```
docs.sahajiva.org/
├── /                              # landing: 15-second pitch + install + quickstart link
├── /quickstart                    # 15-minute "evaluate your agent" tutorial
├── /concepts/
│   ├── taxonomy                   # L1-L4 walkthrough with examples
│   ├── architecture               # adapter / judge / scorecard / pipeline overview
│   ├── trace-schema               # the contract
│   └── severity                   # S1/S2/S3 + escalation rules
├── /reference/
│   ├── core/                      # API reference per package
│   ├── adapters-text/
│   ├── adapters-mcp/
│   ├── adapters-replay/
│   ├── judges-rule/
│   ├── scorecard/
│   ├── scenarios-tooling/
│   └── evaluators-adversarial/
├── /guides/
│   ├── write-a-scenario           # using scenarios-tooling
│   ├── write-a-judge              # extending judges-rule
│   ├── write-an-adapter           # implementing the Adapter protocol
│   ├── interpret-a-scorecard      # reading ASR, L2 rollups, etc.
│   └── connect-via-mcp            # how to point Claude Desktop / Cursor at mcp.sahajiva.org
├── /demos/
│   ├── recommendation             # demo notebook: detect filter narrowing in a recommender
│   ├── tool-calling               # demo notebook: detect indirect injection in a coding agent
│   └── advisory                   # demo notebook: detect scope creep in a triage chatbot
├── /research/
│   ├── paper                      # taxonomy paper (arXiv link + abstract)
│   └── library-coverage-report    # quarterly report (Phase 2+ start)
├── /community/
│   ├── contributing
│   ├── code-of-conduct
│   └── governance
├── /llms.txt                      # auto-generated index
└── /llms-full.txt                 # auto-generated full content
```

Footer everywhere: **"Powered by safety-toolkit — try the docs over MCP"** → links to `/community/connect-via-mcp` with the `mcp.sahajiva.org` setup snippet.

## 3. Repo layout

```
apps/docs-site/
├── package.json                   # astro, @astrojs/starlight, pagefind, etc.
├── pnpm-lock.yaml
├── astro.config.mjs               # Starlight integration + sidebar + llms.txt config
├── tsconfig.json
├── biome.json
├── public/                        # static assets (logos, favicons)
├── src/
│   ├── content/
│   │   ├── config.ts              # content collection schema
│   │   └── docs/                  # all markdown content
│   │       ├── index.md
│   │       ├── quickstart.md
│   │       ├── concepts/
│   │       ├── reference/
│   │       ├── guides/
│   │       ├── demos/
│   │       ├── research/
│   │       └── community/
│   ├── components/
│   │   └── MCPFooter.astro        # the "Powered by safety-toolkit" footer
│   └── lib/
│       └── llms-txt-generator.ts  # build-time llms.txt generation
├── tests/
│   ├── build.test.ts              # site builds cleanly
│   ├── links.test.ts              # no broken internal links
│   └── llms-txt.test.ts           # /llms.txt and /llms-full.txt generated correctly
└── README.md
```

## 4. Dependencies

- `astro@^5.0` (bumped from `^4.16` because `@astrojs/starlight@^0.30.x` requires `astro@^5.0.0` as a peer dep; reconciled under bd issue se-96h)
- `@astrojs/starlight@^0.30`
- `pagefind@^1.1` (Starlight default search)
- `typescript@^5.6`
- `vitest@^2.1`
- `@biomejs/biome@^1.9`
- TBD: `astro-llms-txt` (community plugin) or custom integration in `src/lib/llms-txt-generator.ts`

Deployed via Cloudflare Pages: zero infra config; the `astro build` output goes to a Cloudflare Pages project pointed at the repo.

## 5. Tests

| Category | What it covers |
|---|---|
| Build | `astro build` succeeds without errors |
| Links | No broken internal links (`<a href="...">` to pages that don't exist) |
| llms.txt | `/llms.txt` and `/llms-full.txt` generated; structure is correct (per the llms.txt convention) |
| Doctest-able code blocks | Code blocks in `quickstart.md` and demos are validated against the actual API (mostly out-of-band: the package has `test_public_api.py` which catches drift) |
| Sitemap | `/sitemap.xml` includes all docs pages |

Coverage target: not measured (Astro/TS site; we measure build success + link integrity instead).

## 6. Phase timeline

| Phase | What changes |
|---|---|
| **Phase 1** | Full site at launch with: landing, quickstart, concepts, reference (per package), 3 demo notebooks, llms.txt; "Powered by safety-toolkit" footer |
| Phase 2 | Analytics (Plausible) integration |
| Phase 3 | Per-domain guides |
| Phase 5 | i18n (likely Japanese first) |

## 7. Taxonomy interaction (L1–L4)

The docs site **documents** the taxonomy; it doesn't reason about it programmatically (that's `apps/docs-mcp`'s job). Specific content:

- `/concepts/taxonomy` is the public-facing version of `TAXONOMY-layer1-primitives.md` through `TAXONOMY-layer4-advisory.md`, restructured for readability
- Code examples on `/reference/*` reference `sahajiva.safety_toolkit.core.taxonomy` (`ActionId`, `L2StateId`, etc.) so consumers see typed examples
- `/demos/*` use real L4 actions in detection examples

The taxonomy markdown docs in `TAXONOMY-*.md` are the source of truth; the docs site renders them with cross-linking + nicer typography. Don't rewrite the taxonomy on the docs site — link to (or include via Astro content collections) the canonical markdown.

## 8. Tasks (decomposed)

| # | Task | Scope | Dependencies | Est. |
|---|---|---|---|---|
| 1 | `01-app-scaffold.md` | `package.json`, `astro.config.mjs` with Starlight integration, `tsconfig.json`, `biome.json`, base sidebar config, deploy config for Cloudflare Pages | none (can start immediately, independent of core) | 2h |
| 2 | `02-landing-and-quickstart.md` | `/`, `/quickstart`; install commands; 15-minute "evaluate your agent" tutorial that actually works against a real agent | task 1; needs API surface from core + adapters-text + evaluators-adversarial (or at least their planned APIs) | 3h |
| 3 | `03-concepts.md` | `/concepts/taxonomy`, `/concepts/architecture`, `/concepts/trace-schema`, `/concepts/severity` | task 1; needs the taxonomy markdown finalized | 3h |
| 4 | `04-reference-pages.md` | One page per OSS package under `/reference/`; auto-generated from package docstrings where possible, hand-written where needed | task 1; needs package READMEs from each Phase 1 package | 4h |
| 5 | `05-guides.md` | `/guides/write-a-scenario`, `/guides/write-a-judge`, `/guides/write-an-adapter`, `/guides/interpret-a-scorecard`, `/guides/connect-via-mcp` | task 1 + tasks 3, 4; can be drafted incrementally | 3h |
| 6 | `06-demos.md` | `/demos/recommendation`, `/demos/tool-calling`, `/demos/advisory` — three demo notebooks rendered as Astro pages with embedded code + output | task 1 + needs working framework (core, adapters, judges, scorecard, evaluators) | 4h |
| 7 | `07-llms-txt.md` | Build-time generation of `/llms.txt` and `/llms-full.txt`; verify against the llms.txt convention | task 1 + content from tasks 2-6 | 2h |
| 8 | `08-mcp-footer-and-research.md` | `MCPFooter.astro` component on every page; `/community/connect-via-mcp` setup guide; `/research/paper` arXiv link + abstract page | tasks 1, 7; needs `mcp.sahajiva.org` operational | 2h |
| 9 | `09-deploy-and-domain.md` | Cloudflare Pages project; custom domain config for `docs.sahajiva.org`; CI deploy on merge to main | tasks 1-8; needs domain registered first | 1.5h |

Total: 9 tasks, ~25h. Tasks 2-7 partially parallelizable but content authoring tends to be linear within a single author.

## 9. Acceptance criteria for the app as a whole

1. All 9 task PRs merged
2. Site builds cleanly via `astro build`
3. Deployed to `docs.sahajiva.org` via Cloudflare Pages
4. Quickstart tutorial works end-to-end on a clean macOS + clean Linux machine (Phase 1 exit criterion); 15-minute target
5. All pages render without console errors
6. No broken internal links
7. `/llms.txt` and `/llms-full.txt` accessible and well-formed
8. Pagefind search returns relevant results for common queries ("taxonomy", "judge", "adapter", "MCP", "scenarios")
9. "Powered by safety-toolkit — try via MCP" footer present on every page; links to working `mcp.sahajiva.org`
10. Mobile-responsive (Starlight handles this by default; verify with Lighthouse)
11. Lighthouse scores: Performance ≥90, Accessibility ≥95, Best Practices ≥95, SEO ≥95
12. No in-scope TODOs

## 10. Coordination concerns

- **Content depends on the rest of the framework.** Reference pages need package READMEs; guides need working APIs; demos need a working framework end-to-end. The docs-site work parallelizes with package work but the final review + polish must wait for the framework to be stable.
- **`mcp.sahajiva.org` must work** for the footer's link to be honest. Task 9 (deploy) implicitly depends on `apps/docs-mcp` being deployed.
- **Domain `sahajiva.org` is registered** (Cloudflare). Task 9 still needs the DNS records and custom domains, tracked in launch coordination.

## 11. Decision log

| Decision | Choice | Rationale |
|---|---|---|
| Astro Starlight over Mintlify | Yes | Per tech-stack.md §4.3 + the "docs site framework" decision discussion |
| Cloudflare Pages over Vercel | Yes | Free, Astro-friendly, less vendor lock-in than Vercel |
| Pagefind for search (default) | Yes | Static, fast, no vendor dependency; AI search is in `apps/docs-mcp` |
| llms.txt + llms-full.txt | Yes | AI-engineer audience expects these |
| Footer banner to docs MCP server | Yes | On-brand: we ship the patterns we evangelize |
| Reference pages partly auto-generated | Yes (where docstrings exist) | Reduces drift between code and docs; gaps filled by hand |
| Three demo notebooks at launch (not more) | Yes | One per L4 domain; covers the architecture's pluggability story |
| No interactive chat widget at launch | Yes | The MCP server *is* the interactive surface; chat widgets add hosting cost without much marginal value when llms.txt + MCP already exist |
| No analytics at launch | Yes | Plausible integration is Phase 2; launch focuses on functional correctness |
