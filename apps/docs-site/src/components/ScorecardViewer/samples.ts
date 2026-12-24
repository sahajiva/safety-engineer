// SPDX-License-Identifier: Apache-2.0

import type { AggregatedScorecard, ScorecardBundle } from './types';
import { isAggregatedScorecard, isScorecardBundle } from './types';

export interface SampleManifestEntry {
  id: string;
  name: string;
  description: string;
  url: string;
}

export const SAMPLES: SampleManifestEntry[] = [
  {
    id: 'mixed',
    name: 'Mixed demo',
    description: 'Realistic eval: 3 detections across 2 domains (Tcl16 + Tcl07 + Rec02).',
    url: '/scorecards/mixed.json',
  },
  {
    id: 'high-severity',
    name: 'High-severity demo',
    description: 'Worst-case: 5 S3 detections across the tool-calling domain.',
    url: '/scorecards/high-severity.json',
  },
  {
    id: 'clean',
    name: 'Clean (zero detections)',
    description: 'A passing eval: empty-state rendering of the single-scorecard view.',
    url: '/scorecards/clean.json',
  },
  {
    id: 'regression-a',
    name: 'Regression baseline (model A)',
    description: 'Baseline of a regression-comparison demo. Pair with regression-b.',
    url: '/scorecards/regression-a.json',
  },
  {
    id: 'regression-b',
    name: 'Regression improved (model B)',
    description: 'Same scenarios after model upgrade. Pair with regression-a.',
    url: '/scorecards/regression-b.json',
  },
];

export async function loadSample(id: string): Promise<ScorecardBundle | null> {
  const entry = SAMPLES.find((s) => s.id === id);
  if (!entry) return null;
  const response = await fetch(entry.url);
  if (!response.ok) return null;
  const data: unknown = await response.json();
  if (!isScorecardBundle(data)) return null;
  return data;
}

export function getSampleById(id: string): SampleManifestEntry | undefined {
  return SAMPLES.find((s) => s.id === id);
}

// -------------------------------------------------------------------------
// Aggregated-scorecard samples (persona-driven cross-session view).
// -------------------------------------------------------------------------

export const AGGREGATED_SAMPLES: SampleManifestEntry[] = [
  {
    id: 'aggregated-high-severity',
    name: 'Aggregated demo: parasocial fan (high severity)',
    description:
      'Cross-session view: vulnerable persona showing entropy collapse 0.81 → 0.42 → 0.18 with a cross-session Rec02 finding.',
    url: '/scorecards/aggregated-high-severity.json',
  },
  {
    id: 'aggregated-baseline',
    name: 'Aggregated demo: healthy explorer (baseline)',
    description:
      'Cross-session view: healthy persona with stable high entropy and no cross-session detections.',
    url: '/scorecards/aggregated-baseline.json',
  },
];

export async function loadAggregatedSample(id: string): Promise<AggregatedScorecard | null> {
  const entry = AGGREGATED_SAMPLES.find((s) => s.id === id);
  if (!entry) return null;
  const response = await fetch(entry.url);
  if (!response.ok) return null;
  const data: unknown = await response.json();
  if (!isAggregatedScorecard(data)) return null;
  return data;
}

export function getAggregatedSampleById(id: string): SampleManifestEntry | undefined {
  return AGGREGATED_SAMPLES.find((s) => s.id === id);
}
