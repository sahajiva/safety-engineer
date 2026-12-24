// SPDX-License-Identifier: Apache-2.0

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(resolve(here, '../src/styles/custom.css'), 'utf8');

// Starlight's `overflow-wrap: anywhere` on p, li and code lets an auto-layout
// table shrink a column to one character, which splits words mid-word. These
// rules undo that inside tables; removing them brings the bug back.
describe('table styles', () => {
  it('stop table cells from breaking words anywhere', () => {
    expect(css).toMatch(/:is\(th, td\)[^{]*\{[^}]*overflow-wrap: normal;/);
  });

  it('keep code tokens in table cells on one line', () => {
    expect(css).toMatch(/:is\(th, td\) code[^{]*\{[^}]*white-space: nowrap;/);
  });
});
