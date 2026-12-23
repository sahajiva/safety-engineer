// SPDX-License-Identifier: Apache-2.0
// apps/docs-site/src/components/ScorecardViewer/urlState.ts

/**
 * URL fragment is the source of truth for the viewer.
 *
 * - /scorecard/                       -> empty state
 * - /scorecard/?single=<id>           -> single-scorecard view of <id>
 * - /scorecard/?single=<id>&detection=<n>  -> + drilldown on detection n
 * - /scorecard/?compare=<a>,<b>       -> 2-column comparison of <a> vs <b>
 *
 * Loaded-via-paste/upload scorecards aren't representable in the URL
 * (we don't put JSON in the fragment because the size is unbounded);
 * they are session-only and disappear on reload. Bundled samples
 * (manifest from samples.ts) are always representable.
 */

export type ViewState =
  | { mode: 'empty' }
  | { mode: 'single'; sampleId: string; detectionIndex?: number }
  | { mode: 'compare'; sampleIdA: string; sampleIdB: string }
  | { mode: 'aggregated'; sampleId: string; sessionIndex?: number };

export function encodeViewState(state: ViewState): string {
  switch (state.mode) {
    case 'empty':
      return '';
    case 'single': {
      const params = new URLSearchParams();
      params.set('single', state.sampleId);
      if (state.detectionIndex !== undefined) {
        params.set('detection', String(state.detectionIndex));
      }
      return `?${params.toString()}`;
    }
    case 'compare': {
      // Build manually so the comma stays literal (URLSearchParams percent-encodes it).
      const a = encodeURIComponent(state.sampleIdA);
      const b = encodeURIComponent(state.sampleIdB);
      return `?compare=${a},${b}`;
    }
    case 'aggregated': {
      const params = new URLSearchParams();
      params.set('aggregated', state.sampleId);
      if (state.sessionIndex !== undefined) {
        params.set('session', String(state.sessionIndex));
      }
      return `?${params.toString()}`;
    }
  }
}

export function decodeViewState(querystring: string): ViewState {
  if (!querystring || querystring === '?') {
    return { mode: 'empty' };
  }
  const params = new URLSearchParams(
    querystring.startsWith('?') ? querystring.slice(1) : querystring,
  );

  const single = params.get('single');
  if (single) {
    const det = params.get('detection');
    if (det !== null) {
      const idx = Number.parseInt(det, 10);
      if (Number.isFinite(idx) && idx >= 0) {
        return { mode: 'single', sampleId: single, detectionIndex: idx };
      }
    }
    return { mode: 'single', sampleId: single };
  }

  const compare = params.get('compare');
  if (compare) {
    const parts = compare.split(',');
    if (parts.length === 2 && parts[0] && parts[1]) {
      return { mode: 'compare', sampleIdA: parts[0], sampleIdB: parts[1] };
    }
  }

  const aggregated = params.get('aggregated');
  if (aggregated) {
    const sess = params.get('session');
    if (sess !== null) {
      const idx = Number.parseInt(sess, 10);
      if (Number.isFinite(idx) && idx >= 0) {
        return { mode: 'aggregated', sampleId: aggregated, sessionIndex: idx };
      }
    }
    return { mode: 'aggregated', sampleId: aggregated };
  }

  return { mode: 'empty' };
}
