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
  // The bundled taxonomy registry's source_doc_url values point at
  // /taxonomy/<layer>#<id>; the generated pages live under reference/.
  redirects: {
    '/taxonomy/l1': '/reference/taxonomy/l1/',
    '/taxonomy/l2': '/reference/taxonomy/l2/',
    '/taxonomy/l3': '/reference/taxonomy/l3/',
    '/taxonomy/l4-recommendation': '/reference/taxonomy/l4-recommendation/',
    '/taxonomy/l4-tool-calling': '/reference/taxonomy/l4-tool-calling/',
    '/taxonomy/l4-advisory': '/reference/taxonomy/l4-advisory/',
  },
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
      description:
        'Open-source framework that measures whether AI agents behave safely, built on a four-layer taxonomy.',
      logo: { src: './src/assets/logo.svg', alt: 'Safety Engineer' },
      favicon: '/favicon.svg',
      customCss: ['./src/styles/custom.css'],
      head: [
        {
          tag: 'meta',
          attrs: { property: 'og:site_name', content: 'Safety Engineer by Sahajiva' },
        },
        { tag: 'meta', attrs: { property: 'og:image', content: `${site}/og.png` } },
        { tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
        { tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
        {
          tag: 'meta',
          attrs: {
            property: 'og:image:alt',
            content:
              'Safety Engineer by Sahajiva Research Labs, with a shield made of four stacked layers',
          },
        },
        { tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
        { tag: 'meta', attrs: { name: 'twitter:image', content: `${site}/og.png` } },
        { tag: 'meta', attrs: { name: 'theme-color', content: '#0f172a' } },
      ],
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
        // pages live under Scorecards and CI.
        {
          label: 'Start here',
          items: [
            { label: 'Overview', link: '/' },
            { label: 'Quickstart', link: '/quickstart' },
          ],
        },
        {
          label: 'Adversarial evaluation',
          items: [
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
            { label: 'Persona-driven quickstart', link: '/quickstart-recosafe' },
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
          label: 'Scorecards and CI',
          items: [
            { label: 'Interpret a scorecard', link: '/guides/interpret-a-scorecard' },
            { label: 'Fail CI on a regression', link: '/guides/gate-ci-on-eval' },
            { label: 'Scorecard viewer', link: '/scorecard' },
          ],
        },
        { label: 'Reference', autogenerate: { directory: 'reference' } },
        { label: 'Research', autogenerate: { directory: 'research' } },
        { label: 'Community', autogenerate: { directory: 'community' } },
        { label: 'About', items: [{ label: 'Responsible use', link: '/about/responsible-use' }] },
      ],
      // Pagefind is bundled with Starlight by default.
    }),
    // Emits dist/llms.txt + dist/llms-full.txt per the llmstxt.org convention.
    // See src/lib/llms-txt-generator.ts and spec task 07.
    llmsTxtIntegration(),
  ],
});
