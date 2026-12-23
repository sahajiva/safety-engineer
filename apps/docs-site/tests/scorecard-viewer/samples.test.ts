// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { SAMPLES, getSampleById } from '../../src/components/ScorecardViewer/samples';

describe('SAMPLES manifest', () => {
  it('has the expected five samples in order', () => {
    expect(SAMPLES.map((s) => s.id)).toEqual([
      'mixed',
      'high-severity',
      'clean',
      'regression-a',
      'regression-b',
    ]);
  });

  it('every sample has a public URL under /scorecards/', () => {
    for (const s of SAMPLES) {
      expect(s.url.startsWith('/scorecards/')).toBe(true);
      expect(s.url.endsWith('.json')).toBe(true);
    }
  });
});

describe('getSampleById', () => {
  it('returns the entry for a known id', () => {
    expect(getSampleById('mixed')?.id).toBe('mixed');
  });

  it('returns undefined for an unknown id', () => {
    expect(getSampleById('nonexistent')).toBeUndefined();
  });
});
