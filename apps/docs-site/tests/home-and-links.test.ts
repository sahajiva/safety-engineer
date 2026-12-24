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
const homeSource = resolve(docsSource, 'index.md');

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
    const blob =
      /https:\/\/github\.com\/sahajiva\/safety-engineer\/blob\/[^/]+\/([^)\s#"]+\.md)\b/g;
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
});
