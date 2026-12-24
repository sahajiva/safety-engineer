// SPDX-License-Identifier: Apache-2.0

import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { build } from '../src/build.mjs';

const BANNED = [/pre-release/i, /coming soon/i, /lorem/i, /\bTODO\b/, /\bTBD\b/, /\{\{[^}]*\}\}/];

let out = '';

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const pages = () => files(out).filter((file) => file.endsWith('.html'));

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
      expect(html, file).not.toMatch(/<script\b/i);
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

  it('shows the install command that PyPI serves', () => {
    expect(readFileSync(join(out, 'index.html'), 'utf8')).toContain('pip install safety-engineer');
  });

  it('adds the repository link, and nothing else, once REPO_URL is set', () => {
    const other = mkdtempSync(join(tmpdir(), 'site-test-repo-'));
    try {
      build(other, { repoUrl: 'https://example.test/repo' });
      const html = readFileSync(join(other, 'index.html'), 'utf8');
      expect(html).toContain('<a href="https://example.test/repo">Source repository</a>');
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
