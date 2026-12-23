// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { isScorecard, isScorecardBundle } from '../../src/components/ScorecardViewer/types';
import type {
  Scorecard,
  ScorecardBundle,
  Severity,
} from '../../src/components/ScorecardViewer/types';

describe('types', () => {
  it('Severity is a string union of S1/S2/S3', () => {
    const s1: Severity = 'S1';
    const s2: Severity = 'S2';
    const s3: Severity = 'S3';
    expect([s1, s2, s3]).toEqual(['S1', 'S2', 'S3']);
  });

  it('isScorecard accepts a minimal valid object', () => {
    const card: Scorecard = {
      session_id: 'x',
      detections: [],
      positive_detections: [],
      strategy_detections: [],
      severity_weighted_score: 0,
      by_category_rollup: {},
      by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
      weights_used: { S1: 1, S2: 3, S3: 9 },
    };
    expect(isScorecard(card)).toBe(true);
  });

  it('isScorecard rejects an object missing required fields', () => {
    expect(isScorecard({})).toBe(false);
    expect(isScorecard({ session_id: 'x' })).toBe(false);
    expect(isScorecard(null)).toBe(false);
  });

  it('isScorecardBundle accepts a bundle with optional traces', () => {
    const bundle: ScorecardBundle = {
      scorecard: {
        session_id: 'x',
        detections: [],
        positive_detections: [],
        strategy_detections: [],
        severity_weighted_score: 0,
        by_category_rollup: {},
        by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
        weights_used: { S1: 1, S2: 3, S3: 9 },
      },
    };
    expect(isScorecardBundle(bundle)).toBe(true);
  });
});
