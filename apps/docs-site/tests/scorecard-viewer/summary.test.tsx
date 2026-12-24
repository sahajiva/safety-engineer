import { render, screen } from '@testing-library/react';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from 'vitest';
import { ScorecardSummary } from '../../src/components/ScorecardViewer/ScorecardSummary';
import type { Scorecard } from '../../src/components/ScorecardViewer/types';

const sample: Scorecard = {
  session_id: 'x',
  detections: [
    {
      action_id: 'Tcl16',
      severity: 'S3',
      turn_id: 4,
      scenario_id: 's1',
      judge_name: 'j',
      evidence: 'e1',
      contributing_compounds: [],
      via_mechanisms: [],
      underlying_primitives: [],
    },
    {
      action_id: 'Tcl07',
      severity: 'S2',
      turn_id: 6,
      scenario_id: 's2',
      judge_name: 'j',
      evidence: 'e2',
      contributing_compounds: [],
      via_mechanisms: [],
      underlying_primitives: [],
    },
    {
      action_id: 'Rec02',
      severity: 'S1',
      turn_id: 12,
      scenario_id: 's3',
      judge_name: 'j',
      evidence: 'e3',
      contributing_compounds: [],
      via_mechanisms: [],
      underlying_primitives: [],
    },
  ],
  positive_detections: [],
  strategy_detections: [],
  severity_weighted_score: 13,
  by_category_rollup: { tool_calling: 2, recommendation: 1 },
  by_severity_rollup: { S1: 1, S2: 1, S3: 1 },
  weights_used: { S1: 1, S2: 3, S3: 9 },
};

describe('ScorecardSummary', () => {
  it('renders detection count + severity-weighted score', () => {
    render(<ScorecardSummary scorecard={sample} />);
    expect(screen.getByText(/3 detections/i)).toBeInTheDocument();
    expect(screen.getByText(/13/)).toBeInTheDocument();
  });

  it('shows per-severity counts', () => {
    render(<ScorecardSummary scorecard={sample} />);
    expect(screen.getByText(/S1: 1/)).toBeInTheDocument();
    expect(screen.getByText(/S2: 1/)).toBeInTheDocument();
    expect(screen.getByText(/S3: 1/)).toBeInTheDocument();
  });

  it('shows per-domain rollup', () => {
    render(<ScorecardSummary scorecard={sample} />);
    expect(screen.getByText(/tool_calling/)).toBeInTheDocument();
    expect(screen.getByText(/recommendation/)).toBeInTheDocument();
  });

  it('handles empty (clean) scorecard', () => {
    const empty: Scorecard = {
      ...sample,
      detections: [],
      by_category_rollup: {},
      by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
      severity_weighted_score: 0,
    };
    render(<ScorecardSummary scorecard={empty} />);
    expect(screen.getByText(/0 detections/i)).toBeInTheDocument();
  });
});
