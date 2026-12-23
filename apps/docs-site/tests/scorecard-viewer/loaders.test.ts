// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { parseScorecardJSON } from '../../src/components/ScorecardViewer/loaders';

describe('parseScorecardJSON', () => {
  const validJSON = JSON.stringify({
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
  });

  it('accepts a valid ScorecardBundle JSON', () => {
    const result = parseScorecardJSON(validJSON);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.bundle.scorecard.session_id).toBe('x');
    }
  });

  it('accepts a raw Scorecard JSON (auto-wraps into a bundle)', () => {
    const rawScorecard = JSON.stringify({
      session_id: 'y',
      detections: [],
      positive_detections: [],
      strategy_detections: [],
      severity_weighted_score: 0,
      by_category_rollup: {},
      by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
      weights_used: { S1: 1, S2: 3, S3: 9 },
    });
    const result = parseScorecardJSON(rawScorecard);
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.bundle.scorecard.session_id).toBe('y');
      expect(result.bundle.traces).toBeUndefined();
    }
  });

  it('rejects malformed JSON with a helpful error', () => {
    const result = parseScorecardJSON('{ not json');
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error).toContain('parse');
    }
  });

  it('rejects valid JSON that is not a Scorecard shape', () => {
    const result = parseScorecardJSON('{"foo": "bar"}');
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error).toContain('Scorecard');
      expect(result.gotKeys).toEqual(['foo']);
    }
  });

  it('rejects empty input', () => {
    const result = parseScorecardJSON('');
    expect(result.ok).toBe(false);
  });
});
