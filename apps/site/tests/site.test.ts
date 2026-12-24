// SPDX-License-Identifier: Apache-2.0

import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { build } from '../src/build.mjs';

const BANNED = [/pre-release/i, /coming soon/i, /lorem/i, /\bTODO\b/, /\bTBD\b/, /\{\{[^}]*\}\}/];
const DOCS_URL = 'https://docs.sahajiva.org';
const DOCS_CONTENT = resolve(__dirname, '../../docs-site/src/content/docs');
const MAX_HOME_WORDS = 260;
const MAX_MAIN_WORDS = 130;
const LAB_NAME = 'Sahajiva Research Labs';

let out = '';

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const pages = () => files(out).filter((file) => file.endsWith('.html'));

function visibleText(html: string): string {
  return (html.split(/<body[^>]*>/)[1] ?? '')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&[a-z]+;|&#\d+;/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function resolvesToFile(path: string, from: string): boolean {
  const target = path.startsWith('/') ? join(out, path) : resolve(dirname(from), path);
  return (
    (existsSync(target) && statSync(target).isFile()) || existsSync(join(target, 'index.html'))
  );
}

beforeAll(() => {
  out = mkdtempSync(join(tmpdir(), 'site-test-'));
  build(out);
});

afterAll(() => {
  rmSync(out, { recursive: true, force: true });
});

describe('landing site', () => {
  it('ships the required files', () => {
    for (const name of [
      'index.html',
      'privacy/index.html',
      '404.html',
      'robots.txt',
      'sitemap.xml',
      'favicon.svg',
      'style.css',
      'og.png',
      'apple-touch-icon.png',
      '_headers',
    ]) {
      expect(existsSync(join(out, name)), name).toBe(true);
    }
  });

  it('contains no unfinished-content wording or unresolved placeholders', () => {
    for (const file of files(out)) {
      if (/\.(png)$/.test(file)) continue;
      const text = readFileSync(file, 'utf8');
      for (const pattern of BANNED) {
        expect(text, `${file} ${pattern}`).not.toMatch(pattern);
      }
    }
  });

  it('resolves every internal link, asset and in-page anchor', () => {
    const broken: string[] = [];
    for (const file of pages()) {
      const html = readFileSync(file, 'utf8');
      const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
      for (const match of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
        const url = match[1] ?? '';
        if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(url)) continue;
        const [path = '', fragment] = url.split('#');
        if (path === '' && fragment !== undefined) {
          if (!ids.has(fragment)) broken.push(`${file}: ${url}`);
        } else if (!resolvesToFile(path, file)) {
          broken.push(`${file}: ${url}`);
        }
      }
    }
    expect(broken).toEqual([]);
  });

  it('makes no external request when a page loads', () => {
    for (const file of pages()) {
      const html = readFileSync(file, 'utf8');
      // Structured data is not executed; any other script is.
      expect(html, file).not.toMatch(/<script\b(?![^>]*type="application\/ld\+json")/i);
      expect(html, file).not.toMatch(/<iframe\b/i);
      expect(html, file).not.toMatch(
        /<link\b[^>]*rel="(?:stylesheet|preload|preconnect)"[^>]*href="https?:/i,
      );
      expect(html, file).not.toMatch(/<(?:img|source|video|audio)\b[^>]*src="https?:/i);
    }
    expect(readFileSync(join(out, 'style.css'), 'utf8')).not.toMatch(/@import|url\(/);
  });

  it('keeps the source repository link inside the marked block only', () => {
    for (const file of pages()) {
      expect(readFileSync(file, 'utf8'), file).not.toMatch(/repo:(?:start|end)/);
    }
    const other = mkdtempSync(join(tmpdir(), 'site-test-norepo-'));
    try {
      build(other, { repoUrl: '' });
      expect(readFileSync(join(other, 'index.html'), 'utf8')).not.toMatch(/github\.com/);
    } finally {
      rmSync(other, { recursive: true, force: true });
    }
  });

  it('shows the install command', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    expect(html).toContain("pip install 'sahajiva-safety-toolkit[judges,adapters]'");
  });

  // The home page fits one desktop screen (1280x720 and 1440x900, header and
  // footer included; checked with screenshots). A browser is not available in
  // CI, so this holds the markup to the budget that fit: the hero, one product
  // card, two short lines and nothing else.
  it('keeps the home page to the blocks that fit one screen', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    const main = html.match(/<main[^>]*>([\s\S]*?)<\/main>/)?.[1] ?? '';
    const blocks = [...main.matchAll(/<section\b[^>]*class="([^"]+)"/g)].map((m) => m[1]);
    expect(blocks).toEqual(['hero', 'card product', 'notes']);
    expect(main.match(/<p\b/g) ?? []).toHaveLength(5);
    expect(main.match(/<pre\b/g) ?? []).toHaveLength(1);
    const words = visibleText(main).split(/\s+/).filter(Boolean);
    expect(words.length).toBeLessThanOrEqual(MAX_MAIN_WORDS);
  });

  it('uses no semicolons and at most one em dash in the prose of each page', () => {
    for (const file of pages()) {
      const html = readFileSync(file, 'utf8').replace(
        /<(pre|code|script|style)\b[\s\S]*?<\/\1>/g,
        ' ',
      );
      const text = visibleText(html);
      expect(text, file).not.toContain(';');
      expect((text.match(/\u2014/g) ?? []).length, file).toBeLessThanOrEqual(1);
    }
  });

  it('keeps the home page short', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    const words = visibleText(html).split(/\s+/).filter(Boolean);
    expect(words.length).toBeLessThanOrEqual(MAX_HOME_WORDS);
  });

  it('states the mission in the hero', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    expect(html).toContain('<p class="eyebrow">Mission</p>');
    expect(html).toContain('>We build tools for living alongside AI agents.</h1>');
    expect(html).toContain('We start with safety.');
    expect(visibleText(html)).toContain('does not certify that the agent is safe');
  });

  it('names the lab only in the wordmark and the copyright line', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    const body = html.split(/<body[^>]*>/)[1] ?? '';
    const withoutWordmark = body
      .replace(`<span>${LAB_NAME}</span>`, '')
      .replace(`&copy; 2026 ${LAB_NAME}`, '');
    expect(withoutWordmark).not.toContain(LAB_NAME);
  });

  it('has a header menu of products and a contact link, on every page', () => {
    for (const file of pages()) {
      const html = readFileSync(file, 'utf8');
      const nav = html.match(/<nav aria-label="Main">([\s\S]*?)<\/nav>/)?.[1] ?? '';
      const target = nav.match(/<button\b[^>]*\bpopovertarget="([^"]+)"/)?.[1];
      expect(target, file).toBe('products-menu');
      expect(
        html.match(new RegExp(`<div\\b[^>]*\\bid="${target}"[^>]*\\bpopover>`, 'g')),
        file,
      ).toHaveLength(1);
      expect(html.match(new RegExp(`\\bid="${target}"`, 'g')), file).toHaveLength(1);
      expect(html, file).not.toMatch(/<details\b/);

      const [top = '', panel = ''] = [
        nav.replace(/<div\b[^>]*\bpopover>[\s\S]*<\/div>/, ''),
        nav.match(/<div\b[^>]*\bpopover>([\s\S]*)<\/div>/)?.[1],
      ];
      // The first link is the fallback, hidden where popovers are supported.
      expect(
        [...top.matchAll(/<a\b[^>]*>([^<]*)<\/a>/g)].map((m) => m[1]),
        file,
      ).toEqual(['Products', 'Contact']);
      expect(top, file).toMatch(/<a class="menu-fallback" href="\/?#safety-toolkit">/);

      expect(panel.match(/<li class="menu-product">/g), file).toHaveLength(1);
      expect(panel, file).toContain('Safety Toolkit');
      expect(panel, file).toContain(`href="${DOCS_URL}/">Docs</a>`);
      expect(panel, file).toMatch(/href="\/?#safety-toolkit">Overview<\/a>/);
      expect(nav, file).not.toContain(LAB_NAME);
    }
    // "/#safety-toolkit" on the other pages has to exist on the home page.
    expect(readFileSync(join(out, 'index.html'), 'utf8')).toContain('id="safety-toolkit"');
  });

  it('shows the same version in the menu of every page as on the product card', () => {
    const badges = pages().flatMap((file) =>
      [...readFileSync(file, 'utf8').matchAll(/class="badge">([^<]+)</g)].map((m) => m[1]),
    );
    expect(badges).toHaveLength(pages().length + 1);
    expect(new Set(badges).size).toBe(1);
  });

  it('replaces the menu button with a plain link where popovers are not supported', () => {
    const css = readFileSync(join(out, 'style.css'), 'utf8');
    const block = css.match(/@supports not selector\(:popover-open\) \{([\s\S]*?)\n\}/)?.[1] ?? '';
    expect(block).toMatch(/\.menu-button,\s*\.menu-panel \{\s*display: none;/);
    expect(block).toMatch(/\.menu-fallback \{\s*display: inline;/);
  });

  it('lists only the product that exists', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    expect(html.match(/class="card product"/g) ?? []).toHaveLength(1);
    expect(visibleText(html)).not.toMatch(/not available yet|coming next|roadmap/i);
  });

  it('carries the responsible-use strip and links the full notice', () => {
    const text = visibleText(readFileSync(join(out, 'index.html'), 'utf8'));
    expect(text).toMatch(/simulated\. None is real\./);
    expect(text).toContain('Not medical, legal or financial advice');
    expect(text).toContain('not been reviewed by a clinician');
    expect(text).toContain('authorised to test');
    expect(readFileSync(join(out, 'index.html'), 'utf8')).toContain(
      `href="${DOCS_URL}/about/responsible-use/"`,
    );
  });

  it('links only to docs pages that exist', () => {
    const missing: string[] = [];
    for (const file of pages()) {
      const html = readFileSync(file, 'utf8');
      for (const match of html.matchAll(/\bhref="https:\/\/docs\.sahajiva\.org(\/[^"#]*)?"/g)) {
        const slug = (match[1] ?? '/').replace(/^\/|\/$/g, '');
        const candidates =
          slug === ''
            ? ['index.md', 'index.mdx']
            : [`${slug}.md`, `${slug}.mdx`, `${slug}/index.md`, `${slug}/index.mdx`];
        if (!candidates.some((name) => existsSync(join(DOCS_CONTENT, name)))) {
          missing.push(`${file}: ${match[0]}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('describes the lab in Organization structured data', () => {
    const html = readFileSync(join(out, 'index.html'), 'utf8');
    const json = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)?.[1];
    const data = JSON.parse(json ?? '{}');
    expect(data['@type']).toBe('Organization');
    expect(data.name).toBe('Sahajiva Research Labs');
    expect(data.url).toBe('https://sahajiva.org');
    expect(data.contactPoint.email).toBe('hello@sahajiva.org');
  });

  it('adds the repository link, and nothing else, once REPO_URL is set', () => {
    const other = mkdtempSync(join(tmpdir(), 'site-test-repo-'));
    try {
      build(other, { repoUrl: 'https://example.test/repo' });
      const html = readFileSync(join(other, 'index.html'), 'utf8');
      expect(html).toContain('<a href="https://example.test/repo">GitHub</a>');
      expect(html).not.toMatch(/repo:(?:start|end)/);
    } finally {
      rmSync(other, { recursive: true, force: true });
    }
  });

  it('has Open Graph tags, a canonical URL and a sitemap entry for each public page', () => {
    const index = readFileSync(join(out, 'index.html'), 'utf8');
    for (const tag of ['og:title', 'og:description', 'og:image', 'og:url']) {
      expect(index).toContain(`property="${tag}"`);
    }
    expect(index).toContain('<link rel="canonical" href="https://sahajiva.org/">');
    const sitemap = readFileSync(join(out, 'sitemap.xml'), 'utf8');
    expect(sitemap).toContain('<loc>https://sahajiva.org/</loc>');
    expect(sitemap).toContain('<loc>https://sahajiva.org/privacy/</loc>');
  });
});
