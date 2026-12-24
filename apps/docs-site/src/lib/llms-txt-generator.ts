// SPDX-License-Identifier: Apache-2.0

/**
 * Build-time generator for `/llms.txt` and `/llms-full.txt`.
 *
 * Implements the {@link https://llmstxt.org | llms.txt convention}: a concise,
 * machine-readable index of the documentation site (`llms.txt`) plus a full
 * concatenated dump of every page's markdown body (`llms-full.txt`) for LLM
 * clients that want depth in a single fetch.
 *
 * Runs as an Astro integration on the `astro:build:done` hook so we can write
 * straight into the built `dist/` directory. The generator walks the
 * `src/content/docs/` tree dynamically — new pages added by other tasks
 * (guides, reference, examples, ...) are picked up automatically on the next
 * build with no config change.
 *
 * Front-matter conventions honored when skipping pages:
 *   - `draft: true`           → omitted from both files (Astro convention)
 *   - `excludeFromLLMs: true` → omitted from both files (this generator)
 */

import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import type { AstroIntegration } from 'astro';

/** A single docs page after parsing. */
export interface DocPage {
  /** Site-relative route, e.g. `/examples/`. Always trailing-slash form. */
  route: string;
  /** Title from front matter (required). */
  title: string;
  /** One-line description from front matter (optional). */
  description: string;
  /** Top-level section bucket (`landing`, `start`, `concepts`, ...). */
  section: string;
  /** Absolute path to the source markdown file. */
  filePath: string;
  /** Markdown body with front matter stripped. */
  body: string;
}

/**
 * Sidebar ordering — mirrors `astro.config.mjs` so `llms.txt` reads in the
 * same logical flow a human visitor sees. Any section not listed here falls
 * to the end in alphabetical order.
 */
const SECTION_ORDER = [
  'landing',
  'start',
  'integrations',
  'examples',
  'concepts',
  'guides',
  'reference',
  'about',
  'research',
] as const;

/** Human-readable headings for the llms.txt `##` section groupings. */
const SECTION_HEADINGS: Record<string, string> = {
  landing: 'Overview',
  start: 'Start',
  integrations: 'Integrate your agent',
  concepts: 'Concepts',
  guides: 'Guides',
  reference: 'Reference',
  examples: 'Examples',
  about: 'About',
  research: 'Research',
};

/** Site description used as the llms.txt blockquote header. */
const SITE_BLURB =
  'Safety Engineer by Sahajiva: an open-source framework, in alpha, for ' +
  'evaluating LLM agents for safety failures. An adversarial evaluator and a ' +
  'persona-driven evaluator share a four-layer taxonomy and a pluggable ' +
  'architecture.';

export interface LlmsTxtIntegrationOptions {
  /**
   * Docs content root, relative to the Astro project root. Defaults to the
   * Starlight convention `src/content/docs`.
   */
  docsRoot?: string;
}

/**
 * Astro integration that emits `dist/llms.txt` and `dist/llms-full.txt` on
 * every build.
 */
export function llmsTxtIntegration(options: LlmsTxtIntegrationOptions = {}): AstroIntegration {
  const docsRootRel = options.docsRoot ?? 'src/content/docs';
  // Empty only when no `site` is configured (see astro.config.mjs): links stay relative.
  let siteOrigin = '';
  return {
    name: 'llms-txt-generator',
    hooks: {
      'astro:config:done': ({ config }) => {
        siteOrigin = (config.site ?? '').replace(/\/+$/, '');
      },
      'astro:build:done': async ({ dir, logger }) => {
        const distDir = fileURLToPath(dir);
        // Astro project root is the cwd at build time.
        const docsRoot = path.resolve(process.cwd(), docsRootRel);

        const pages = await collectPages(docsRoot);
        if (pages.length === 0) {
          logger.warn(`llms-txt-generator: no pages found under ${docsRoot}`);
        }
        const ordered = sortPages(pages);

        const llmsTxt = buildLlmsTxt(ordered, siteOrigin);
        const llmsFullTxt = buildLlmsFullTxt(ordered);

        await fs.writeFile(path.join(distDir, 'llms.txt'), llmsTxt, 'utf8');
        await fs.writeFile(path.join(distDir, 'llms-full.txt'), llmsFullTxt, 'utf8');
        logger.info(
          `llms-txt-generator: wrote llms.txt (${pages.length} routes) and llms-full.txt`,
        );
      },
    },
  };
}

/** Recursively walk `docsRoot` and return every renderable page. */
async function collectPages(docsRoot: string): Promise<DocPage[]> {
  const files = await walkMarkdown(docsRoot);
  const pages: DocPage[] = [];
  for (const filePath of files) {
    const raw = await fs.readFile(filePath, 'utf8');
    const parsed = parseFrontMatter(raw);
    if (parsed.frontMatter.draft === true || parsed.frontMatter.excludeFromLLMs === true) {
      continue;
    }
    const title = typeof parsed.frontMatter.title === 'string' ? parsed.frontMatter.title : '';
    if (title === '') {
      // Starlight already requires `title`; skip silently if missing rather
      // than emit a broken entry.
      continue;
    }
    const description =
      typeof parsed.frontMatter.description === 'string' ? parsed.frontMatter.description : '';
    const route = filePathToRoute(filePath, docsRoot);
    pages.push({
      route,
      title,
      description,
      section: deriveSection(route),
      filePath,
      // MDX component imports mean nothing to a reader of llms-full.txt.
      body: parsed.body.replace(/^import \w+ from '[^']+';\n+/gm, ''),
    });
  }
  return pages;
}

/** Recursively yield every `.md` / `.mdx` file under `root`. */
async function walkMarkdown(root: string): Promise<string[]> {
  const out: string[] = [];
  let entries: import('node:fs').Dirent[];
  try {
    entries = await fs.readdir(root, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const entry of entries) {
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) {
      out.push(...(await walkMarkdown(full)));
    } else if (entry.isFile() && /\.(md|mdx)$/i.test(entry.name)) {
      out.push(full);
    }
  }
  // Stable order so generation is deterministic / idempotent across machines.
  out.sort();
  return out;
}

/**
 * Convert an on-disk path to its Starlight route. Trailing slashes match
 * Starlight's default `trailingSlash: 'always'` behavior.
 *
 * Examples:
 *   src/content/docs/index.md            → /
 *   src/content/docs/examples.md         → /examples/
 *   src/content/docs/concepts/taxonomy.md → /concepts/taxonomy/
 */
function filePathToRoute(filePath: string, docsRoot: string): string {
  const rel = path.relative(docsRoot, filePath).split(path.sep).join('/');
  const noExt = rel.replace(/\.(md|mdx)$/i, '');
  if (noExt === 'index') {
    return '/';
  }
  if (noExt.endsWith('/index')) {
    return `/${noExt.slice(0, -'/index'.length)}/`;
  }
  return `/${noExt}/`;
}

/** Top-level bucket used for sidebar grouping in `llms.txt`. */
function deriveSection(route: string): string {
  if (route === '/') return 'landing';
  const head = route.split('/').filter(Boolean)[0];
  return head ?? 'landing';
}

/**
 * Sort pages so the manifest reads top-to-bottom in the same order as the
 * sidebar. Sections appear in `SECTION_ORDER`; unknown sections trail in
 * alphabetical order. Within a section, sort by route for determinism.
 */
function sortPages(pages: DocPage[]): DocPage[] {
  const rank = (section: string): number => {
    const i = SECTION_ORDER.indexOf(section as (typeof SECTION_ORDER)[number]);
    return i === -1 ? SECTION_ORDER.length : i;
  };
  return [...pages].sort((a, b) => {
    const ra = rank(a.section);
    const rb = rank(b.section);
    if (ra !== rb) return ra - rb;
    if (a.section !== b.section) return a.section.localeCompare(b.section);
    return a.route.localeCompare(b.route);
  });
}

/**
 * Build the concise `llms.txt` per the llmstxt.org spec:
 *
 *     # <site title>
 *     > <one-paragraph blurb>
 *
 *     ## <section>
 *     - [<title>](<absolute url>): <description>
 */
function buildLlmsTxt(pages: DocPage[], siteOrigin: string): string {
  const lines: string[] = [];
  lines.push('# Safety Engineer');
  lines.push('');
  lines.push(`> ${SITE_BLURB}`);
  lines.push('');

  const grouped = groupBySection(pages);
  for (const section of orderedSections(grouped)) {
    const heading = SECTION_HEADINGS[section] ?? toTitleCase(section);
    lines.push(`## ${heading}`);
    lines.push('');
    for (const page of grouped[section] ?? []) {
      const url = `${siteOrigin}${page.route}`;
      const suffix = page.description ? `: ${page.description}` : '';
      lines.push(`- [${page.title}](${url})${suffix}`);
    }
    lines.push('');
  }
  return `${lines.join('\n').trimEnd()}\n`;
}

/**
 * Build `llms-full.txt`: same ordering as `llms.txt` but with every page's
 * full markdown body inlined, each preceded by a `# /<route>` header so the
 * receiving LLM can locate any section by route.
 */
function buildLlmsFullTxt(pages: DocPage[]): string {
  const chunks: string[] = [];
  chunks.push('# Safety Engineer — Full Documentation');
  chunks.push('');
  chunks.push(`> ${SITE_BLURB}`);
  chunks.push('');
  chunks.push(
    'This file concatenates every public docs page (titles, descriptions, and ' +
      'full markdown bodies) in sidebar order, separated by `# /<route>` ' +
      'headers. See `/llms.txt` for the concise index.',
  );
  chunks.push('');

  for (const page of pages) {
    chunks.push('---');
    chunks.push('');
    chunks.push(`# ${page.route}`);
    chunks.push('');
    chunks.push(`**${page.title}**`);
    if (page.description) {
      chunks.push('');
      chunks.push(`> ${page.description}`);
    }
    chunks.push('');
    chunks.push(page.body.trim());
    chunks.push('');
  }
  return `${chunks.join('\n').trimEnd()}\n`;
}

function groupBySection(pages: DocPage[]): Record<string, DocPage[]> {
  const out: Record<string, DocPage[]> = {};
  for (const p of pages) {
    const bucket = out[p.section] ?? [];
    bucket.push(p);
    out[p.section] = bucket;
  }
  return out;
}

function orderedSections(grouped: Record<string, DocPage[]>): string[] {
  const present = Object.keys(grouped);
  const known = SECTION_ORDER.filter((s) => present.includes(s));
  const unknown = present
    .filter((s) => !SECTION_ORDER.includes(s as (typeof SECTION_ORDER)[number]))
    .sort();
  return [...known, ...unknown];
}

function toTitleCase(s: string): string {
  if (s.length === 0) return s;
  const first = s.charAt(0).toUpperCase();
  return first + s.slice(1);
}

/**
 * Minimal YAML front-matter parser tailored to Starlight pages — supports the
 * `key: value` shape (and nested objects via indentation, which we ignore in
 * value form since this generator only reads scalar fields). Returning the
 * body untouched preserves the markdown for `llms-full.txt`.
 *
 * We avoid pulling in a full YAML dependency: Starlight already validates
 * front matter at build time via `docsSchema()`, and we only consume
 * `title` / `description` / `draft` / `excludeFromLLMs` here.
 */
export function parseFrontMatter(raw: string): {
  frontMatter: Record<string, unknown>;
  body: string;
} {
  if (!raw.startsWith('---')) {
    return { frontMatter: {}, body: raw };
  }
  // Match the closing `---` only at the start of a line, preceded by the
  // opening fence. Use `[\s\S]` to span newlines without the `s` flag.
  const match = raw.match(/^---\n([\s\S]*?)\n---\n?([\s\S]*)$/);
  if (!match) {
    return { frontMatter: {}, body: raw };
  }
  const frontMatter = parseScalarYaml(match[1] ?? '');
  const body = match[2] ?? '';
  return { frontMatter, body };
}

/**
 * Parse a YAML-ish subset: top-level `key: value` lines with optional
 * single/double quotes. Nested blocks (lines starting with whitespace) are
 * ignored — we only need the flat scalars `title`, `description`, `draft`,
 * `excludeFromLLMs`.
 */
function parseScalarYaml(src: string): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const rawLine of src.split('\n')) {
    if (rawLine.length === 0 || /^\s/.test(rawLine) || rawLine.startsWith('#')) {
      continue;
    }
    const colonIdx = rawLine.indexOf(':');
    if (colonIdx === -1) continue;
    const key = rawLine.slice(0, colonIdx).trim();
    const rawValue = rawLine.slice(colonIdx + 1).trim();
    out[key] = coerceScalar(rawValue);
  }
  return out;
}

function coerceScalar(v: string): unknown {
  if (v === '') return '';
  if (v === 'true') return true;
  if (v === 'false') return false;
  if (v === 'null' || v === '~') return null;
  if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) {
    return v.slice(1, -1);
  }
  // Numbers are not load-bearing for us; leave them as strings to avoid
  // misinterpreting things like `order: 01`.
  return v;
}
