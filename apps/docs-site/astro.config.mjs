import react from '@astrojs/react';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';
import { defineConfig } from 'astro/config';
import { llmsTxtIntegration } from './src/lib/llms-txt-generator.ts';

// The one place the public URL of this site is set. Defaults to the
// production host; a build for another host (a preview, a fork) sets
// DOCS_SITE_URL.
const DEFAULT_DOCS_SITE_URL = 'https://docs.sahajiva.org';
const site = process.env.DOCS_SITE_URL || DEFAULT_DOCS_SITE_URL;

// https://astro.build/config
export default defineConfig({
  site,
  integrations: [
    // Mermaid integration must run BEFORE Starlight so the remark plugin
    // rewrites ` ```mermaid ` fences into rendered SVG/<pre> placeholders
    // before Starlight processes the markdown. `autoTheme` syncs Mermaid's
    // light/dark palette to Starlight's data-theme attribute.
    // See apps/docs-site/src/content/docs/concepts/{taxonomy,architecture}.md
    // for the two diagrams this powers.
    mermaid({
      theme: 'default',
      autoTheme: true,
    }),
    react(),
    starlight({
      title: 'Safety Engineer',
      description: 'Open-source AI safety evaluation framework.',
      logo: { src: './src/assets/logo.svg' },
      social: {
        github: 'https://github.com/sahajiva/safety-engineer',
      },
      components: {
        // Global "Powered by safety-engineer — try the docs over MCP" footer.
        // See src/components/MCPFooter.astro and spec task 08.
        Footer: './src/components/MCPFooter.astro',
      },
      sidebar: [
        // One product, two evaluators: each gets its own top-level group so
        // the first-touch user can pick a lane. Shared "how to read results"
        // pages live under Scorecard tools.
        {
          label: 'Adversarial evaluation',
          items: [
            { label: 'Overview', link: '/' },
            { label: 'Quickstart', link: '/quickstart' },
            { label: 'Tool-calling demo', link: '/demos/tool-calling' },
            { label: 'Advisory demo', link: '/demos/advisory' },
            { label: 'Write a scenario', link: '/guides/write-a-scenario' },
            { label: 'Write an adapter', link: '/guides/write-an-adapter' },
            { label: 'Write a judge', link: '/guides/write-a-judge' },
            { label: 'Detect leaks with honeytokens', link: '/guides/use-honeytokens' },
            { label: 'Write a taxonomy pack', link: '/guides/write-a-taxonomy-pack' },
            { label: 'Write a judge-manifest pack', link: '/guides/write-a-judge-manifest-pack' },
          ],
        },
        {
          label: 'Persona-driven evaluation',
          items: [
            { label: 'Quickstart', link: '/quickstart-recosafe' },
            { label: 'Recommendation demo', link: '/demos/recommendation' },
            { label: 'Persona-driven eval', link: '/concepts/persona-driven-eval' },
          ],
        },
        {
          label: 'Concepts',
          items: [
            { label: 'Taxonomy', link: '/concepts/taxonomy' },
            { label: 'Severity', link: '/concepts/severity' },
            { label: 'Trace schema', link: '/concepts/trace-schema' },
            { label: 'Architecture', link: '/concepts/architecture' },
          ],
        },
        {
          label: 'Scorecard tools',
          items: [
            { label: 'Interpret a scorecard', link: '/guides/interpret-a-scorecard' },
            { label: 'Fail CI on a regression', link: '/guides/gate-ci-on-eval' },
            { label: 'Scorecard viewer', link: '/scorecard' },
          ],
        },
        { label: 'Reference', autogenerate: { directory: 'reference' } },
        { label: 'Research', autogenerate: { directory: 'research' } },
        { label: 'Community', autogenerate: { directory: 'community' } },
      ],
      // Pagefind is bundled with Starlight by default.
    }),
    // Emits dist/llms.txt + dist/llms-full.txt per the llmstxt.org convention.
    // See src/lib/llms-txt-generator.ts and spec task 07.
    llmsTxtIntegration(),
  ],
});
