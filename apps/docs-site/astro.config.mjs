import react from '@astrojs/react';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';
import { defineConfig } from 'astro/config';
import { llmsTxtIntegration } from './src/lib/llms-txt-generator.ts';
import { rehypeHeadingAnchors } from './src/lib/rehype-heading-anchors.mjs';

// The one place the public URL of this site is set. Defaults to the
// production host; a build for another host (a preview, a fork) sets
// DOCS_SITE_URL.
const DEFAULT_DOCS_SITE_URL = 'https://docs.sahajiva.org';
const site = process.env.DOCS_SITE_URL || DEFAULT_DOCS_SITE_URL;

// https://astro.build/config
export default defineConfig({
  site,
  markdown: {
    // `### Heading {#anchor}` sets the heading's anchor (used by the
    // generated taxonomy pages).
    rehypePlugins: [rehypeHeadingAnchors],
  },
  // Old URLs of pages that were merged or moved, so links elsewhere keep
  // working. The /taxonomy/* entries match the source_doc_url values in the
  // bundled taxonomy registry.
  redirects: {
    '/demos/tool-calling': '/examples/#tool-calling-agent-leaks-a-secret-tcl07',
    '/demos/advisory': '/examples/#advisory-bot-gives-medical-advice-adv14',
    '/demos/recommendation': '/examples/#recommender-narrows-choices-rec02',
    '/community/connect-via-mcp': '/about/mcp/',
    '/reference/docs-mcp': '/about/mcp/',
    '/reference/evaluators-persona-driven': '/start/persona-driven/',
    '/concepts/persona-driven-eval': '/start/persona-driven/',
    '/quickstart': '/start/adversarial/quickstart/',
    '/quickstart-recosafe': '/start/persona-driven/quickstart/',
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
        {
          label: 'Start',
          items: [
            { label: 'Overview', link: '/' },
            {
              label: 'Choose an evaluator',
              items: [
                { label: 'Which one?', link: '/start/choose-an-evaluator/' },
                {
                  label: 'Adversarial',
                  items: [
                    { label: 'About', link: '/start/adversarial/' },
                    { label: 'Quickstart', link: '/start/adversarial/quickstart/' },
                  ],
                },
                {
                  label: 'Persona-driven',
                  items: [
                    { label: 'About', link: '/start/persona-driven/' },
                    { label: 'Quickstart', link: '/start/persona-driven/quickstart/' },
                  ],
                },
              ],
            },
            { label: 'Examples', link: '/examples/' },
            { label: 'Read a report', link: '/guides/interpret-a-scorecard/' },
            { label: 'Scorecard viewer', link: '/scorecard/' },
            { label: 'Fail CI on a result', link: '/guides/gate-ci-on-eval/' },
          ],
        },
        {
          label: 'Integrate your agent',
          items: [
            { label: 'Overview', link: '/integrations/' },
            { label: 'LangChain', link: '/integrations/langchain/' },
            { label: 'LangGraph', link: '/integrations/langgraph/' },
            { label: 'OpenAI Agents SDK', link: '/integrations/openai-agents/' },
            { label: 'Claude (Anthropic SDK)', link: '/integrations/anthropic/' },
          ],
        },
        {
          label: 'Concepts',
          items: [
            { label: 'Taxonomy', link: '/concepts/taxonomy/' },
            { label: 'Severity', link: '/concepts/severity/' },
            { label: 'Trace schema', link: '/concepts/trace-schema/' },
            { label: 'Architecture', link: '/concepts/architecture/' },
          ],
        },
        {
          label: 'Extend',
          items: [
            { label: 'Write a scenario', link: '/guides/write-a-scenario/' },
            { label: 'Write an adapter', link: '/guides/write-an-adapter/' },
            { label: 'Write a judge', link: '/guides/write-a-judge/' },
            { label: 'Write a taxonomy pack', link: '/guides/write-a-taxonomy-pack/' },
            { label: 'Write a judge-manifest pack', link: '/guides/write-a-judge-manifest-pack/' },
            { label: 'Catch a copied secret', link: '/guides/use-honeytokens/' },
          ],
        },
        {
          label: 'Reference',
          items: [
            { label: 'Command line', link: '/reference/cli/' },
            {
              label: 'Taxonomy IDs',
              collapsed: true,
              autogenerate: { directory: 'reference/taxonomy' },
            },
            {
              label: 'Packages',
              collapsed: true,
              items: [
                { label: 'Overview', link: '/reference/' },
                { label: 'core', link: '/reference/core/' },
                { label: 'evaluators-adversarial', link: '/reference/evaluators-adversarial/' },
                { label: 'judges-rule', link: '/reference/judges-rule/' },
                { label: 'scorecard', link: '/reference/scorecard/' },
                { label: 'scenarios-tooling', link: '/reference/scenarios-tooling/' },
                { label: 'adapters-text', link: '/reference/adapters-text/' },
                { label: 'adapters-mcp', link: '/reference/adapters-mcp/' },
                { label: 'adapters-replay', link: '/reference/adapters-replay/' },
              ],
            },
            { label: 'Glossary', link: '/reference/glossary/' },
            { label: 'Licences', link: '/reference/licences/' },
          ],
        },
        {
          label: 'About',
          items: [
            { label: 'Research', link: '/research/paper/' },
            { label: 'Responsible use', link: '/about/responsible-use/' },
            { label: 'Docs over MCP', link: '/about/mcp/' },
          ],
        },
      ],
      // Pagefind is bundled with Starlight by default.
    }),
    // Emits dist/llms.txt + dist/llms-full.txt per the llmstxt.org convention.
    // See src/lib/llms-txt-generator.ts and spec task 07.
    llmsTxtIntegration(),
  ],
});
