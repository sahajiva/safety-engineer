// SPDX-License-Identifier: Apache-2.0

import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, rmSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const dist = resolve(root, 'dist');

describe('docs-site build smoke test', () => {
  it('runs `astro build` without error and produces dist/', () => {
    if (existsSync(dist)) {
      rmSync(dist, { recursive: true, force: true });
    }

    // execFileSync avoids spawning a shell; args are passed as an array.
    expect(() => {
      execFileSync('pnpm', ['exec', 'astro', 'build'], {
        cwd: root,
        stdio: 'pipe',
        env: { ...process.env, CI: '1' },
      });
    }).not.toThrow();

    expect(existsSync(dist)).toBe(true);
    expect(existsSync(resolve(dist, 'index.html'))).toBe(true);
  }, 120_000);
});

describe('docs-site public URL', () => {
  it('takes the site URL from DOCS_SITE_URL and nowhere else', () => {
    const out = resolve(root, 'dist-site-url-test');
    rmSync(out, { recursive: true, force: true });
    try {
      execFileSync('pnpm', ['exec', 'astro', 'build', '--outDir', out], {
        cwd: root,
        stdio: 'pipe',
        env: { ...process.env, CI: '1', DOCS_SITE_URL: 'https://docs.example.test' },
      });
      const index = readFileSync(resolve(out, 'index.html'), 'utf8');
      expect(index).toContain('<link rel="canonical" href="https://docs.example.test/"');
      expect(existsSync(resolve(out, 'sitemap-index.xml'))).toBe(true);
    } finally {
      rmSync(out, { recursive: true, force: true });
    }
  }, 120_000);
});
