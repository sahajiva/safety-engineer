// SPDX-License-Identifier: Apache-2.0

import type { Scorecard, ScorecardBundle } from './types';
import { isScorecard, isScorecardBundle } from './types';

export type LoadResult =
  | { ok: true; bundle: ScorecardBundle }
  | { ok: false; error: string; gotKeys?: string[] };

/**
 * Parse a string that may be either a ScorecardBundle JSON
 * (with a `scorecard` key) or a bare Scorecard JSON. Auto-wraps the
 * bare form into a bundle for uniform downstream rendering.
 */
export function parseScorecardJSON(input: string): LoadResult {
  const trimmed = input.trim();
  if (!trimmed) {
    return { ok: false, error: 'Empty input. Paste a Scorecard JSON or load a sample.' };
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    return {
      ok: false,
      error: `JSON parse error: ${message}`,
    };
  }

  if (isScorecardBundle(parsed)) {
    return { ok: true, bundle: parsed };
  }

  if (isScorecard(parsed)) {
    return { ok: true, bundle: { scorecard: parsed as Scorecard } };
  }

  // Neither shape matched -- surface what we got for debuggability.
  const gotKeys =
    parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? Object.keys(parsed as Record<string, unknown>)
      : [];
  return {
    ok: false,
    error:
      "This doesn't look like a Scorecard or ScorecardBundle. " +
      'A ScorecardBundle has a top-level `scorecard` object with ' +
      '`session_id`, `detections`, `positive_detections`, `strategy_detections`, ' +
      '`severity_weighted_score`, `by_category_rollup`, `by_severity_rollup`, ' +
      'and `weights_used` fields.',
    gotKeys,
  };
}
