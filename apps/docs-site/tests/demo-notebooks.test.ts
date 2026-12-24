// SPDX-License-Identifier: Apache-2.0

import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const examples = resolve(here, '../src/content/docs/examples.md');
const repo = resolve(here, '../../..');
const blob = 'https://github.com/sahajiva/safety-engineer/blob/main/';

describe('examples page', () => {
  it.each([
    ['recommendation', 'examples/notebooks/recommendation.ipynb'],
    ['tool-calling', 'examples/notebooks/tool_calling.ipynb'],
    ['advisory', 'examples/notebooks/advisory.ipynb'],
  ])('%s links to its notebook', (_domain, notebook) => {
    const markdown = readFileSync(examples, 'utf8');

    expect(markdown).toContain(`${blob}${notebook}`);
    expect(existsSync(resolve(repo, notebook))).toBe(true);
  });
});
