# Components

Astro and React components used by the docs site.

## `Facts.astro` and `Cards.astro`

Two wrappers that replace most tables, for use in `.mdx` pages. Each takes a
plain markdown list as its content and needs no JavaScript. Styles are in
`src/styles/custom.css`.

- `<Facts>`: each item starts with a bold term (an option, a field, a name)
  and the rest is its description. The term gets its own line, so nothing
  scrolls sideways on a phone.
- `<Cards columns={2 | 3}>`: each item is one link (the card title) and one
  line of text. The whole card is the link.

Keep a real table only to compare a few items across a few attributes: at
most 5 body rows and 4 columns. `tests/home-and-links.test.ts` enforces that
limit on the built site.

## `MCPFooter.astro`

Starlight footer override. It adds one line with the lab link and a pointer to
the docs MCP server on every page, and drops the default footer on the splash
home page so that page fits one screen. Configured via `astro.config.mjs` Starlight overrides.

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
