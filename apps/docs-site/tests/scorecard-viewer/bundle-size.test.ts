// SPDX-License-Identifier: Apache-2.0
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';
import { describe, expect, it } from 'vitest';

describe('ScorecardViewer bundle size', () => {
  it('react island bundle is under 50KB gzipped', () => {
    // Find the ScorecardViewer chunk(s) in dist/_astro/ after a pnpm build.
    // This test is best-effort: it runs ONLY if a build has been produced.
    const distAstro = 'dist/_astro';
    let chunks: { name: string; size: number }[] = [];
    try {
      const files = readdirSync(distAstro);
      chunks = files
        .filter((f) => f.includes('ScorecardViewer') && f.endsWith('.js'))
        .map((f) => {
          const path = join(distAstro, f);
          const content = readFileSync(path);
          const gz = gzipSync(content);
          return { name: f, size: gz.length };
        });
    } catch {
      // dist/ not present (build not run). Skip the gate; vitest counts as pass.
      console.warn('dist/_astro not present; skipping bundle-size gate (run `pnpm build` first)');
      return;
    }
    if (chunks.length === 0) {
      console.warn('No ScorecardViewer chunk found; skipping');
      return;
    }
    const total = chunks.reduce((sum, c) => sum + c.size, 0);
    console.log(
      `ScorecardViewer bundle (gzipped): ${(total / 1024).toFixed(1)} KB across ${chunks.length} chunk(s)`,
    );
    expect(total).toBeLessThan(50 * 1024);
  });
});
