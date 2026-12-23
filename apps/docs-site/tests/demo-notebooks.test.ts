// SPDX-License-Identifier: Apache-2.0

import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const demos = resolve(here, '../src/content/docs/demos');
const repo = resolve(here, '../../..');
const blob = 'https://github.com/sahajiva/safety-engineer/blob/main/';

describe('demo pages', () => {
  it.each([
    ['recommendation', 'examples/notebooks/recommendation.ipynb'],
    ['tool-calling', 'examples/notebooks/tool_calling.ipynb'],
    ['advisory', 'examples/notebooks/advisory.ipynb'],
  ])('%s links to its notebook', (page, notebook) => {
    const markdown = readFileSync(resolve(demos, `${page}.md`), 'utf8');

    expect(markdown).toContain(`${blob}${notebook}`);
    expect(existsSync(resolve(repo, notebook))).toBe(true);
  });
});
