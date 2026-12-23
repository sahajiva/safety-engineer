// SPDX-License-Identifier: Apache-2.0
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
import '@testing-library/jest-dom/vitest';

// @testing-library/react only auto-cleans when vitest `globals: true` is set.
// We keep globals off (to keep test files explicit about imports), so unmount
// the DOM between tests ourselves to prevent stale renders bleeding across
// `it()` blocks (e.g. multiple textareas matching `getByRole('textbox')`).
afterEach(() => {
  cleanup();
});
