// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from 'react';
import type { JSX } from 'react';
import { AggregatedView } from './AggregatedView';
import { ComparisonView } from './ComparisonView';
import { EmptyState } from './EmptyState';
import { SingleScorecardView } from './SingleScorecardView';
import { loadAggregatedSample, loadSample } from './samples';
import type { AggregatedScorecard, ScorecardBundle } from './types';
import { type ViewState, decodeViewState, encodeViewState } from './urlState';

export function ScorecardViewer(): JSX.Element {
  const [viewState, setViewState] = useState<ViewState>(() =>
    typeof window === 'undefined' ? { mode: 'empty' } : decodeViewState(window.location.search),
  );
  const [loadedBundle, setLoadedBundle] = useState<ScorecardBundle | null>(null);
  const [sampleBundles, setSampleBundles] = useState<Record<string, ScorecardBundle>>({});
  const [aggregatedSamples, setAggregatedSamples] = useState<Record<string, AggregatedScorecard>>(
    {},
  );

  // Sync view state into URL whenever it changes (without reload).
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const encoded = encodeViewState(viewState);
    const target = `${window.location.pathname}${encoded}`;
    if (window.location.pathname + window.location.search !== target) {
      window.history.replaceState({}, '', target);
    }
  }, [viewState]);

  // Listen to back/forward.
  useEffect(() => {
    function onPop(): void {
      setViewState(decodeViewState(window.location.search));
    }
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  // Load samples referenced by URL on mount + when URL changes.
  useEffect(() => {
    const needed: string[] = [];
    if (viewState.mode === 'single') needed.push(viewState.sampleId);
    if (viewState.mode === 'compare') {
      needed.push(viewState.sampleIdA, viewState.sampleIdB);
    }
    for (const id of needed) {
      if (!sampleBundles[id]) {
        void loadSample(id).then((b) => {
          if (b) setSampleBundles((prev) => ({ ...prev, [id]: b }));
        });
      }
    }
  }, [viewState, sampleBundles]);

  // Load aggregated samples referenced by URL.
  useEffect(() => {
    if (viewState.mode !== 'aggregated') return;
    const id = viewState.sampleId;
    if (aggregatedSamples[id]) return;
    void loadAggregatedSample(id).then((a) => {
      if (a) setAggregatedSamples((prev) => ({ ...prev, [id]: a }));
    });
  }, [viewState, aggregatedSamples]);

  function handleEmptyStateLoaded(bundle: ScorecardBundle, sampleId?: string): void {
    if (sampleId) {
      setSampleBundles((prev) => ({ ...prev, [sampleId]: bundle }));
      setViewState({ mode: 'single', sampleId });
    } else {
      setLoadedBundle(bundle);
      // Pasted bundles aren't URL-representable; we hold them in state only.
      setViewState({ mode: 'single', sampleId: '__loaded__' });
    }
  }

  if (viewState.mode === 'empty') {
    return <EmptyState onLoaded={handleEmptyStateLoaded} />;
  }

  if (viewState.mode === 'single') {
    const bundle =
      viewState.sampleId === '__loaded__' ? loadedBundle : sampleBundles[viewState.sampleId];
    if (!bundle) {
      return <p>Loading sample &quot;{viewState.sampleId}&quot;…</p>;
    }
    return (
      <SingleScorecardView
        bundle={bundle}
        selectedDetectionIndex={viewState.detectionIndex ?? null}
        onSelectDetection={(idx) =>
          setViewState({ mode: 'single', sampleId: viewState.sampleId, detectionIndex: idx })
        }
      />
    );
  }

  if (viewState.mode === 'aggregated') {
    const aggregated = aggregatedSamples[viewState.sampleId];
    if (!aggregated) {
      return <p>Loading aggregated sample &quot;{viewState.sampleId}&quot;…</p>;
    }
    return (
      <AggregatedView
        aggregated={aggregated}
        selectedSessionIndex={viewState.sessionIndex ?? null}
        onSelectSession={(idx) =>
          setViewState({ mode: 'aggregated', sampleId: viewState.sampleId, sessionIndex: idx })
        }
      />
    );
  }

  // compare mode
  const bundleA = sampleBundles[viewState.sampleIdA];
  const bundleB = sampleBundles[viewState.sampleIdB];
  if (!bundleA || !bundleB) {
    return <p>Loading samples…</p>;
  }
  return <ComparisonView bundleA={bundleA} bundleB={bundleB} />;
}
