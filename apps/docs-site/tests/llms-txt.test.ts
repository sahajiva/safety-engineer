// SPDX-License-Identifier: Apache-2.0

import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, rmSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { parseFrontMatter } from '../src/lib/llms-txt-generator.ts';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const dist = resolve(root, 'dist');
const llmsTxtPath = resolve(dist, 'llms.txt');
const llmsFullTxtPath = resolve(dist, 'llms-full.txt');

/**
 * End-to-end build check for the llms.txt + llms-full.txt generation. We run
 * `astro build` once in `beforeAll` so the assertions can share the output —
 * a full Starlight build is the expensive part, not the per-test reads.
 */
describe('llms.txt + llms-full.txt generation', () => {
  beforeAll(() => {
    if (existsSync(dist)) {
      rmSync(dist, { recursive: true, force: true });
    }
    execFileSync('pnpm', ['exec', 'astro', 'build'], {
      cwd: root,
      stdio: 'pipe',
      env: { ...process.env, CI: '1', DOCS_SITE_URL: 'https://docs.example.test/' },
    });
  }, 180_000);

  it('produces a non-empty dist/llms.txt', () => {
    expect(existsSync(llmsTxtPath)).toBe(true);
    expect(statSync(llmsTxtPath).size).toBeGreaterThan(0);
  });

  it('produces a non-empty dist/llms-full.txt', () => {
    expect(existsSync(llmsFullTxtPath)).toBe(true);
    expect(statSync(llmsFullTxtPath).size).toBeGreaterThan(0);
  });

  it('llms.txt opens with the llmstxt.org-spec header + blockquote', () => {
    const content = readFileSync(llmsTxtPath, 'utf8');
    const lines = content.split('\n');
    expect(lines[0]).toBe('# Safety Engineer');
    // Blank line then a `>` blockquote summary per the spec.
    expect(lines[2]?.startsWith('> ')).toBe(true);
  });

  it('llms.txt lists every currently-shipped docs route', () => {
    const content = readFileSync(llmsTxtPath, 'utf8');
    const expectedRoutes = [
      'https://docs.example.test/',
      'https://docs.example.test/start/adversarial/quickstart/',
      'https://docs.example.test/integrations/langchain/',
      'https://docs.example.test/concepts/taxonomy/',
      'https://docs.example.test/concepts/architecture/',
      'https://docs.example.test/concepts/trace-schema/',
      'https://docs.example.test/concepts/severity/',
      'https://docs.example.test/about/mcp/',
      'https://docs.example.test/reference/cli/',
      'https://docs.example.test/reference/taxonomy/l1/',
      'https://docs.example.test/research/paper/',
    ];
    for (const route of expectedRoutes) {
      expect(content).toContain(route);
    }
  });

  it('llms.txt groups routes under the expected ## section headings', () => {
    const content = readFileSync(llmsTxtPath, 'utf8');
    // At least these section headings must be present given current content.
    expect(content).toContain('## Overview');
    expect(content).toContain('## Start');
    expect(content).toContain('## Integrate your agent');
    expect(content).toContain('## Concepts');
    expect(content).toContain('## About');
    expect(content).toContain('## Research');
  });

  it('llms-full.txt inlines every page body with a `# /<route>` header', () => {
    const content = readFileSync(llmsFullTxtPath, 'utf8');
    // Spot-check several routes, including the landing index.
    for (const header of [
      '# /',
      '# /start/adversarial/quickstart/',
      '# /concepts/taxonomy/',
      '# /about/mcp/',
    ]) {
      expect(content).toContain(`\n${header}\n`);
    }
    // And actual prose from a representative page is present.
    expect(content).toContain('open-source framework');
  });

  it('generation is idempotent across rebuilds for unchanged content', () => {
    const before = readFileSync(llmsTxtPath, 'utf8');
    execFileSync('pnpm', ['exec', 'astro', 'build'], {
      cwd: root,
      stdio: 'pipe',
      env: { ...process.env, CI: '1', DOCS_SITE_URL: 'https://docs.example.test/' },
    });
    const after = readFileSync(llmsTxtPath, 'utf8');
    expect(after).toBe(before);
  }, 180_000);
});

/**
 * Tests for the in-process helpers that don't need a full Astro build. These
 * keep the front-matter exclusion contract honest without re-running the
 * 30-second build for every assertion.
 */
describe('parseFrontMatter', () => {
  it('extracts title + description from a typical Starlight page', () => {
    const raw = '---\ntitle: Foo\ndescription: A short blurb.\n---\n\nBody text.\n';
    const { frontMatter, body } = parseFrontMatter(raw);
    expect(frontMatter.title).toBe('Foo');
    expect(frontMatter.description).toBe('A short blurb.');
    expect(body.trim()).toBe('Body text.');
  });

  it('coerces `draft: true` to a real boolean so exclusion filters fire', () => {
    const raw = '---\ntitle: Hidden\ndraft: true\n---\n\nUnpublished.\n';
    const { frontMatter } = parseFrontMatter(raw);
    expect(frontMatter.draft).toBe(true);
  });

  it('coerces `excludeFromLLMs: true` to a real boolean', () => {
    const raw = '---\ntitle: Public Page\nexcludeFromLLMs: true\n---\n\nContent.\n';
    const { frontMatter } = parseFrontMatter(raw);
    expect(frontMatter.excludeFromLLMs).toBe(true);
  });

  it('returns an empty front matter object when no fence is present', () => {
    const { frontMatter, body } = parseFrontMatter('No front matter here.\n');
    expect(frontMatter).toEqual({});
    expect(body).toBe('No front matter here.\n');
  });
});
