// SPDX-License-Identifier: Apache-2.0

import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const out = resolve(root, 'dist-links-test');
const docsSource = resolve(root, 'src/content/docs');
const homeSource = resolve(docsSource, 'index.mdx');

// Repository markdown a docs page may link to. Planning and spec documents
// (taxonomy drafts, architecture notes, agent instructions) are not for
// readers of the site; the facts they hold belong on a docs page.
const LINKABLE_REPO_MARKDOWN =
  /^(?:CONTRIBUTING|SECURITY|CODE_OF_CONDUCT)\.md$|(?:^|\/)README\.md$/;

// Markdown file names a rendered page may show. Readers need the contributing,
// security and README files; `summary.md` is a file the eval Action writes.
// Any other name is a planning or source file that means nothing to a reader.
const SHOWABLE_MARKDOWN_NAMES = new Set([
  'CONTRIBUTING.md',
  'SECURITY.md',
  'README.md',
  'summary.md',
]);

function visibleText(html: string): string {
  return html
    .replace(/<script\b[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style\b[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&[a-z]+;|&#\d+;/gi, ' ');
}

// Words that would make the home page read as unfinished.
const BANNED = [/pre-release/i, /coming soon/i, /lorem/i, /\bTODO\b/, /\{\{[^}]*\}\}/, /\bTBD\b/];

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.mdx?$/.test(name) ? [path] : [];
  });
}

function htmlFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      return name === 'pagefind' ? [] : htmlFiles(path);
    }
    return path.endsWith('.html') ? [path] : [];
  });
}

function targetOf(base: string, urlPath: string, file: string): string {
  return urlPath.startsWith('/') ? join(base, urlPath) : resolve(dirname(file), urlPath);
}

function isRedirect(file: string): boolean {
  return readFileSync(file, 'utf8').includes('http-equiv="refresh"');
}

function resolvesInside(base: string, urlPath: string, file: string): boolean {
  const target = urlPath.startsWith('/') ? join(base, urlPath) : resolve(dirname(file), urlPath);
  return (
    (existsSync(target) && statSync(target).isFile()) ||
    existsSync(join(target, 'index.html')) ||
    existsSync(`${target}.html`)
  );
}

describe('docs home page', () => {
  it('has no unfinished-content wording in its source', () => {
    const text = readFileSync(homeSource, 'utf8');
    for (const pattern of BANNED) {
      expect(text, String(pattern)).not.toMatch(pattern);
    }
  });
});

describe('docs sources', () => {
  it('link to no planning or spec document in the repository', () => {
    const blob = /https:\/\/github\.com\/sahajiva\/safety-toolkit\/blob\/[^/]+\/([^)\s#"]+\.md)\b/g;
    const found: string[] = [];
    for (const file of sourceFiles(docsSource)) {
      for (const match of readFileSync(file, 'utf8').matchAll(blob)) {
        const target = match[1] ?? '';
        if (!LINKABLE_REPO_MARKDOWN.test(target))
          found.push(`${file.slice(docsSource.length)}: ${target}`);
      }
    }
    expect(found).toEqual([]);
  });
});

describe('built docs site', () => {
  beforeAll(() => {
    rmSync(out, { recursive: true, force: true });
    execFileSync('pnpm', ['exec', 'astro', 'build', '--outDir', out], {
      cwd: root,
      stdio: 'pipe',
      env: { ...process.env, CI: '1' },
    });
  }, 120_000);

  afterAll(() => {
    rmSync(out, { recursive: true, force: true });
  });

  it('has no unfinished-content wording on the rendered home page', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    for (const pattern of BANNED) {
      expect(html, String(pattern)).not.toMatch(pattern);
    }
  });

  it('links back to the lab site and describes every page', () => {
    const missing: string[] = [];
    for (const file of htmlFiles(out)) {
      const html = readFileSync(file, 'utf8');
      if (html.includes('name="robots" content="noindex')) continue;
      if (!html.includes('href="https://sahajiva.org"')) missing.push(`${file}: lab link`);
      if (!/<meta name="description" content="[^"]{20,}"/.test(html)) {
        missing.push(`${file}: description`);
      }
    }
    expect(missing).toEqual([]);
  });

  it('shows no markdown file names outside the allow-list', () => {
    const found: string[] = [];
    for (const file of htmlFiles(out)) {
      if (isRedirect(file)) continue;
      const text = visibleText(readFileSync(file, 'utf8'));
      for (const match of text.matchAll(/[\w./-]*?([\w-]+\.mdx?)\b/g)) {
        const name = match[1] ?? '';
        if (!SHOWABLE_MARKDOWN_NAMES.has(name)) {
          found.push(`${file.slice(out.length)}: ${match[0]}`);
        }
      }
    }
    expect(found).toEqual([]);
  });

  it('resolves every internal link and asset reference', () => {
    const broken: string[] = [];
    for (const file of htmlFiles(out)) {
      const html = readFileSync(file, 'utf8');
      for (const match of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
        const url = match[1] ?? '';
        if (/^(?:[a-z][a-z0-9+.-]*:|\/\/|#)/i.test(url)) continue;
        const path = url.split('#')[0]?.split('?')[0] ?? '';
        if (path === '') continue;
        if (!resolvesInside(out, path, file)) {
          broken.push(`${file.slice(out.length)}: ${url}`);
        }
      }
    }
    expect(broken).toEqual([]);
  });

  it('links to current pages, not to the redirects left for removed ones', () => {
    const stale: string[] = [];
    for (const file of htmlFiles(out)) {
      if (isRedirect(file)) continue;
      const html = readFileSync(file, 'utf8');
      for (const match of html.matchAll(/\bhref="([^"]+)"/g)) {
        const url = match[1] ?? '';
        if (/^(?:[a-z][a-z0-9+.-]*:|\/\/|#)/i.test(url)) continue;
        const path = url.split('#')[0]?.split('?')[0] ?? '';
        if (path === '') continue;
        const page = join(targetOf(out, path, file), 'index.html');
        if (existsSync(page) && isRedirect(page)) {
          stale.push(`${file.slice(out.length)}: ${url}`);
        }
      }
    }
    expect(stale).toEqual([]);
  });

  it('links only to heading anchors that exist', () => {
    const missing: string[] = [];
    for (const file of htmlFiles(out)) {
      const html = readFileSync(file, 'utf8');
      for (const match of html.matchAll(/\bhref="([^"#]*)#([^"]+)"/g)) {
        const path = match[1] ?? '';
        const fragment = decodeURIComponent(match[2] ?? '');
        if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(path)) continue;
        const target = path === '' ? file : join(targetOf(out, path, file), 'index.html');
        if (!existsSync(target)) continue;
        if (!readFileSync(target, 'utf8').includes(`id="${fragment}"`)) {
          missing.push(`${file.slice(out.length)}: ${path}#${fragment}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });

  // Prose rules for every page a person reads. The generated taxonomy pages
  // quote the registry's own descriptions, so they are exempt.
  it('has no semicolon and at most one em dash in the prose of a page', () => {
    const found: string[] = [];
    for (const file of contentPages()) {
      if (file.includes('/reference/taxonomy/')) continue;
      const text = proseOf(readFileSync(file, 'utf8'));
      if (text.includes(';')) found.push(`${file.slice(out.length)}: ${aroundFirst(text, ';')}`);
      const dashes = text.match(/\u2014/g) ?? [];
      if (dashes.length > 1) found.push(`${file.slice(out.length)}: ${dashes.length} em dashes`);
    }
    expect(found).toEqual([]);
  });

  it('has no em dash in a heading', () => {
    const found: string[] = [];
    for (const file of contentPages()) {
      if (file.includes('/reference/taxonomy/')) continue;
      for (const match of readFileSync(file, 'utf8').matchAll(
        /<h[1-6][^>]*>([\s\S]*?)<\/h[1-6]>/g,
      )) {
        if ((match[1] ?? '').includes('\u2014'))
          found.push(`${file.slice(out.length)}: ${match[1]}`);
      }
    }
    expect(found).toEqual([]);
  });

  // A table is kept only to compare a few items across a few attributes.
  it('keeps every table within 5 body rows and 4 columns', () => {
    const found: string[] = [];
    for (const file of contentPages()) {
      for (const match of readFileSync(file, 'utf8').matchAll(/<table\b[\s\S]*?<\/table>/g)) {
        const table = match[0];
        const columns = (table.match(/<tr\b[\s\S]*?<\/tr>/)?.[0].match(/<t[hd]\b/g) ?? []).length;
        const body = table.match(/<tbody\b[\s\S]*?<\/tbody>/)?.[0] ?? '';
        const rows = (body.match(/<tr\b/g) ?? []).length;
        if (columns > 4 || rows > 5) found.push(`${file.slice(out.length)}: ${rows}x${columns}`);
      }
    }
    expect(found).toEqual([]);
  });

  it('sends every redirect to a page and anchor that exist', () => {
    const block = readFileSync(resolve(root, 'astro.config.mjs'), 'utf8').match(
      /redirects: \{([\s\S]*?)\n {2}\},/,
    )?.[1];
    const redirects = [...(block ?? '').matchAll(/'([^']+)': '([^']+)'/g)].map(
      (m): [string, string] => [m[1] ?? '', m[2] ?? ''],
    );
    expect(redirects.length).toBeGreaterThan(0);
    const broken: string[] = [];
    for (const [from, to] of redirects) {
      const page = join(out, from, 'index.html');
      if (!existsSync(page) || !isRedirect(page)) {
        broken.push(`${from}: no redirect page`);
        continue;
      }
      const [path = '', fragment] = String(to).split('#');
      const target = join(out, path, 'index.html');
      if (!existsSync(target) || isRedirect(target)) broken.push(`${from} -> ${to}: no page`);
      else if (fragment && !readFileSync(target, 'utf8').includes(`id="${fragment}"`)) {
        broken.push(`${from} -> ${to}: no anchor`);
      }
    }
    expect(broken).toEqual([]);
  });

  it('lists every ID of a generated taxonomy page in its right-hand index', () => {
    const missing: string[] = [];
    const dir = join(out, 'reference', 'taxonomy');
    for (const name of readdirSync(dir)) {
      const file = join(dir, name, 'index.html');
      if (!existsSync(file)) continue;
      const html = readFileSync(file, 'utf8');
      const toc = html.match(/<starlight-toc\b[\s\S]*?<\/starlight-toc>/)?.[0] ?? '';
      const ids = [...html.matchAll(/<h3 id="([^"]+)"/g)].map((m) => m[1]);
      for (const id of ids) {
        if (!toc.includes(`href="#${id}"`)) missing.push(`${name}: #${id}`);
      }
      // The renames page lists old codes; the entries are on the other pages.
      if (name !== 'code-renames') expect(ids.length, name).toBeGreaterThan(0);
    }
    expect(missing).toEqual([]);
  });

  // The home page fits one desktop screen (1280x720 and 1440x900, header and
  // footer included), checked with screenshots. No browser runs in CI, so this
  // holds the markup to the budget that fit: a hero with two buttons, one
  // short paragraph, three cards and one closing line.
  it('keeps the home page to the blocks that fit one screen', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    const content = (
      html.match(/<div class="sl-markdown-content">([\s\S]*?)<footer\b/)?.[1] ?? ''
    ).trim();
    expect(content).not.toBe('');
    expect(content.match(/<h[2-6]\b/g) ?? []).toHaveLength(0);
    expect(content.match(/<li\b/g) ?? []).toHaveLength(3);
    expect(content.match(/<p\b/g) ?? []).toHaveLength(2);
    const actions = html.match(/<div class="sl-flex actions[^"]*">([\s\S]*?)<\/div>/)?.[1] ?? '';
    expect(actions.match(/<a\b/g) ?? []).toHaveLength(2);
    const words = visibleText(content).split(/\s+/).filter(Boolean);
    expect(words.length).toBeLessThanOrEqual(90);
    expect(html).not.toContain('class="pagination-links');
  });
});

/**
 * Built documentation pages: not redirects, not the 404 page, and not the
 * sample report, which is output of the command line that the docs link to.
 */
function contentPages(): string[] {
  return htmlFiles(out).filter(
    (file) => !isRedirect(file) && !/(?:404|sample-report)\.html$/.test(file),
  );
}

/** The visible prose of a page's main column, without code, diagrams or the TOC. */
function proseOf(html: string): string {
  const main = html.match(/<main\b[\s\S]*<\/main>/)?.[0] ?? '';
  return visibleText(
    main
      // Copy buttons hold the code in an attribute that may contain `>`.
      .replace(/\sdata-code="[^"]*"/g, '')
      .replace(/<(pre|code|svg|starlight-toc|mobile-starlight-toc)\b[\s\S]*?<\/\1>/gi, ' ')
      .replace(/<!--[\s\S]*?-->/g, ' ')
      .replace(/&#59;|&semi;/g, ';')
      .replace(/&#8212;|&mdash;/g, '\u2014'),
  );
}

function aroundFirst(text: string, needle: string): string {
  const i = text.indexOf(needle);
  return text.slice(Math.max(0, i - 60), i + 20).replace(/\s+/g, ' ');
}
