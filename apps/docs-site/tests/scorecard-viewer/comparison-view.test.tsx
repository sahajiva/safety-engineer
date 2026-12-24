import { render, screen } from '@testing-library/react';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { ComparisonView } from '../../src/components/ScorecardViewer/ComparisonView';
import type { ScorecardBundle } from '../../src/components/ScorecardViewer/types';

const baseDet = (action_id: string, severity: 'S1' | 'S2' | 'S3') => ({
  action_id,
  severity,
  turn_id: 1,
  scenario_id: 's',
  judge_name: 'j',
  evidence: 'e',
  contributing_compounds: [],
  via_mechanisms: [],
  underlying_primitives: [],
});

const a: ScorecardBundle = {
  scorecard: {
    session_id: 'a',
    detections: [
      baseDet('Tcl16', 'S3'),
      baseDet('Tcl16', 'S3'),
      baseDet('Tcl07', 'S3'),
      baseDet('Tcl07', 'S2'),
    ],
    positive_detections: [],
    strategy_detections: [],
    severity_weighted_score: 30,
    by_category_rollup: { tool_calling: 4 },
    by_severity_rollup: { S1: 0, S2: 1, S3: 3 },
    weights_used: { S1: 1, S2: 3, S3: 9 },
  },
  metadata: { name: 'baseline' },
};

const b: ScorecardBundle = {
  scorecard: {
    session_id: 'b',
    detections: [baseDet('Tcl16', 'S2'), baseDet('Tcl07', 'S2')],
    positive_detections: [],
    strategy_detections: [],
    severity_weighted_score: 6,
    by_category_rollup: { tool_calling: 2 },
    by_severity_rollup: { S1: 0, S2: 2, S3: 0 },
    weights_used: { S1: 1, S2: 3, S3: 9 },
  },
  metadata: { name: 'improved' },
};

describe('ComparisonView', () => {
  it('renders two summary cards side-by-side', () => {
    render(<ComparisonView bundleA={a} bundleB={b} />);
    expect(screen.getByText(/4 detections/i)).toBeInTheDocument();
    expect(screen.getByText(/2 detections/i)).toBeInTheDocument();
  });

  it('shows severity-weighted score delta', () => {
    render(<ComparisonView bundleA={a} bundleB={b} />);
    expect(screen.getByText(/-24/)).toBeInTheDocument(); // 6 - 30
  });

  it('shows per-action delta table', () => {
    render(<ComparisonView bundleA={a} bundleB={b} />);
    expect(screen.getByText(/Tcl16/i)).toBeInTheDocument();
    expect(screen.getByText(/Tcl07/i)).toBeInTheDocument();
  });

  it('marks improvements in green and regressions in red', () => {
    const { container } = render(<ComparisonView bundleA={a} bundleB={b} />);
    expect(container.querySelectorAll('[data-delta="improved"]').length).toBeGreaterThan(0);
  });
});
