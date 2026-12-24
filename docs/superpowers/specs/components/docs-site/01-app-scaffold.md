# Task 1: App scaffold + Starlight setup + Cloudflare config

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task; foundation
> **Dependencies:** none — can start immediately, independent of core
> **Parallelizable with:** none directly; blocks tasks 2–8

---

## 1. Scope

Set up `apps/docs-site/` skeleton: `package.json` with Astro + Starlight + Pagefind, `astro.config.mjs` with Starlight integration + sidebar config, `tsconfig.json` (strict), `biome.json`, base content collection schema, Cloudflare Pages deploy config.

This task ships the empty site that builds cleanly; content comes in tasks 2-8.

## 2. Inputs

- `components/docs-site/overview.md`
- `2026-05-14-tech-stack.md` §4.2, §4.3, §4.4 (TS tooling, docs site, hosting)
- `2026-05-14-conventions.md` §4 (TS layout)

## 3. Outputs

```
apps/docs-site/
├── package.json
├── pnpm-lock.yaml
├── astro.config.mjs             # Starlight integration + sidebar + llms.txt placeholder
├── tsconfig.json                # strict
├── biome.json                   # lint + format
├── public/                      # static assets (logo placeholder, favicon)
│   └── favicon.svg
├── src/
│   ├── content/
│   │   ├── config.ts            # Starlight + content collection schema
│   │   └── docs/
│   │       └── index.md         # minimal landing placeholder (full landing in task 2)
│   └── components/              # placeholder for MCPFooter (task 8)
├── tests/
│   └── build.test.ts            # site builds; basic smoke
├── .gitignore
└── README.md                    # how to run locally + deploy notes
```

## 4. Implementation notes

### 4.1 `package.json`

> **Astro 5 pin note:** `@astrojs/starlight@^0.30.x` declares `peerDependencies.astro: ^5.0.0`, so Astro must be pinned to `^5.0` (not `^4.16`). The original `astro@^4.16 + starlight@^0.30` combo was unsatisfiable; this spec was reconciled with the shipped versions under bd issue se-96h.

```json
{
  "name": "@sahajiva/safety-toolkit-docs-site",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "astro dev",
    "build": "astro build",
    "preview": "astro preview",
    "lint": "biome check src",
    "format": "biome format --write src",
    "test": "vitest run"
  },
  "dependencies": {
    "astro": "^5.0",
    "@astrojs/starlight": "^0.30",
    "pagefind": "^1.1"
  },
  "devDependencies": {
    "typescript": "^5.6",
    "vitest": "^2.1",
    "@biomejs/biome": "^1.9"
  }
}
```

### 4.2 `astro.config.mjs`

```js
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  site: 'https://docs.sahajiva.org',
  integrations: [
    starlight({
      title: 'Safety Toolkit',
      description: 'Open-source AI safety evaluation framework.',
      logo: { src: './src/assets/logo.svg' },
      social: { github: 'https://github.com/sahajiva/safety-toolkit' },
      sidebar: [
        { label: 'Quickstart', link: '/quickstart' },
        { label: 'Concepts', autogenerate: { directory: 'concepts' } },
        { label: 'Reference', autogenerate: { directory: 'reference' } },
        { label: 'Guides', autogenerate: { directory: 'guides' } },
        { label: 'Demos', autogenerate: { directory: 'demos' } },
        { label: 'Research', autogenerate: { directory: 'research' } },
        { label: 'Community', autogenerate: { directory: 'community' } },
      ],
      // Pagefind is bundled with Starlight by default
      // llms.txt integration added in task 7
    }),
  ],
});
```

### 4.3 Cloudflare Pages deploy

Repo-level: a Cloudflare Pages project pointing at `apps/docs-site/` directory. Build command `pnpm install && pnpm build`. Output directory `dist/`. Custom domain config in task 9.

For local testing: `pnpm dev` serves at `http://localhost:4321`.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `pnpm install` succeeds in `apps/docs-site/` | manual |
| 2 | `pnpm build` produces `dist/` | manual |
| 3 | `pnpm dev` serves the site locally | manual |
| 4 | Astro Starlight loads with basic sidebar (Quickstart, Concepts, Reference, Guides, Demos, Research, Community) | manual |
| 5 | `pnpm lint` and `pnpm format` pass | `pnpm lint` |
| 6 | Vitest can run a basic build smoke test | `pnpm test` |
| 7 | Sidebar entries reference correct directories (matching task plan) | inspect `astro.config.mjs` |
| 8 | `tsconfig.json` strict mode enabled | inspect |
| 9 | `biome.json` configured per conventions.md §4 | inspect |

## 6. Definition of Done

Per implementation-overview.md §8. All 9 met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **pnpm workspaces** — the root `pnpm-workspace.yaml` includes `apps/docs-site` so the workspace `pnpm install` works from repo root too.
- **Starlight version pinning** — Starlight is pre-1.0; pin to a known-working minor.
- **Cloudflare Pages auto-deploys on push** once configured (in task 9). For now, local dev is the verification.
- **Don't add real content yet.** Just the skeleton. Tasks 2-8 add content.
