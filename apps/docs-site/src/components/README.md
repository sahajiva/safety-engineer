# Components

Astro and React components used by the docs site.

## `MCPFooter.astro`

Starlight footer component that surfaces the public MCP server endpoint
on every page. Configured via `astro.config.mjs` Starlight overrides.

## `ScorecardViewer/`

Client-side React island powering the `/scorecard/` page. Lets a user
paste / upload / load-sample a `Scorecard` JSON and drill into any
detection — conversation turn that triggered it, judge + evidence, and
the L4 → L3 → L2 → L1 taxonomy chain. Also renders a side-by-side
comparison view for paired scorecards.

Entry point: `ScorecardViewer/index.tsx` (mounted with
`client:only="react"` from `src/content/docs/scorecard.mdx`).

State model: URL fragment is the source of truth. No backend, no
`localStorage`. Pasted bundles are session-only; sample bundles round-trip
through `?single=<id>` / `?compare=<a>,<b>`.

Component map:

- `EmptyState.tsx` — paste / upload / sample chooser
- `SingleScorecardView.tsx` — composite: summary + list + drilldown
- `ComparisonView.tsx` — side-by-side delta for two scorecards
- `ScorecardSummary.tsx` — detection count + severity-weighted score card
- `DetectionList.tsx` — sortable rows; severity-desc default
- `DetectionDrilldown.tsx` — conversation timeline + evidence + chain
- `TaxonomyChain.tsx` — L4 → L3 → L2 → L1 hierarchy (deep-links to `/concepts/taxonomy/`)
- `ExportButtons.tsx` — JSON / Markdown / Open-in-Langfuse
- `loaders.ts`, `samples.ts`, `urlState.ts`, `types.ts` — pure-TS helpers
- `styles.module.css` — scoped styles for the island

Tests live under `apps/docs-site/tests/scorecard-viewer/` and include a
bundle-weight gate (<50 KB gzipped).
