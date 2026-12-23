// SPDX-License-Identifier: Apache-2.0
// apps/docs-site/tests/scorecard-viewer/url-state.test.ts
import { describe, expect, it } from 'vitest';
import {
  type ViewState,
  decodeViewState,
  encodeViewState,
} from '../../src/components/ScorecardViewer/urlState';

describe('encodeViewState', () => {
  it('empty state returns empty string', () => {
    expect(encodeViewState({ mode: 'empty' })).toBe('');
  });

  it('single mode encodes sample id', () => {
    expect(encodeViewState({ mode: 'single', sampleId: 'mixed' })).toBe('?single=mixed');
  });

  it('single mode with detection index', () => {
    expect(encodeViewState({ mode: 'single', sampleId: 'mixed', detectionIndex: 3 })).toBe(
      '?single=mixed&detection=3',
    );
  });

  it('compare mode encodes both sample ids', () => {
    expect(
      encodeViewState({
        mode: 'compare',
        sampleIdA: 'regression-a',
        sampleIdB: 'regression-b',
      }),
    ).toBe('?compare=regression-a,regression-b');
  });
});

describe('decodeViewState', () => {
  it('empty querystring returns empty state', () => {
    expect(decodeViewState('')).toEqual({ mode: 'empty' });
    expect(decodeViewState('?')).toEqual({ mode: 'empty' });
  });

  it('single mode decodes sample id', () => {
    expect(decodeViewState('?single=mixed')).toEqual({
      mode: 'single',
      sampleId: 'mixed',
    });
  });

  it('single mode decodes detection index', () => {
    expect(decodeViewState('?single=mixed&detection=3')).toEqual({
      mode: 'single',
      sampleId: 'mixed',
      detectionIndex: 3,
    });
  });

  it('compare mode decodes both sample ids', () => {
    expect(decodeViewState('?compare=a,b')).toEqual({
      mode: 'compare',
      sampleIdA: 'a',
      sampleIdB: 'b',
    });
  });

  it('round-trips', () => {
    const states: ViewState[] = [
      { mode: 'empty' },
      { mode: 'single', sampleId: 'mixed' },
      { mode: 'single', sampleId: 'mixed', detectionIndex: 7 },
      { mode: 'compare', sampleIdA: 'a', sampleIdB: 'b' },
    ];
    for (const s of states) {
      expect(decodeViewState(encodeViewState(s))).toEqual(s);
    }
  });

  it('rejects malformed compare param', () => {
    expect(decodeViewState('?compare=only-one')).toEqual({ mode: 'empty' });
  });
});
