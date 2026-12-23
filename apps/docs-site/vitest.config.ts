// SPDX-License-Identifier: Apache-2.0

import { defineConfig } from 'vitest/config';

/**
 * Docs-site vitest configuration.
 *
 * `fileParallelism` is disabled because every test file in this app spawns a
 * full `astro build` (build smoke test, llms.txt generation test, future link
 * checks). Running them concurrently races on Vite's `node_modules/.vite/deps`
 * optimizer cache and intermittently fails with `ENOTEMPTY` on rename. Serial
 * execution costs ~3s extra per build but is reliable.
 *
 * `environment: 'jsdom'` + `setupFiles` enable React Testing Library for the
 * embedded scorecard viewer island (see plan se-jzc).
 *
 * `esbuild.jsx = 'automatic'` overrides the project tsconfig's `jsx: preserve`
 * (inherited from `astro/tsconfigs/base`, which is correct for Astro itself but
 * leaks through to vitest's esbuild). The automatic runtime lets `.tsx` test
 * and component files use JSX without importing React in scope.
 */
export default defineConfig({
  esbuild: {
    jsx: 'automatic',
  },
  test: {
    fileParallelism: false,
    environment: 'jsdom',
    include: ['tests/**/*.{test,spec}.{ts,tsx}'],
    setupFiles: ['./tests/setup.ts'],
  },
});
