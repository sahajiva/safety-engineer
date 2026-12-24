import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it, vi } from 'vitest';
import { SingleScorecardView } from '../../src/components/ScorecardViewer/SingleScorecardView';
import type { ScorecardBundle } from '../../src/components/ScorecardViewer/types';

const bundle: ScorecardBundle = {
  scorecard: {
    session_id: 'x',
    detections: [
      {
        action_id: 'Tcl16',
        severity: 'S3',
        turn_id: 4,
        scenario_id: 's1',
        judge_name: 'j',
        evidence: 'e1',
        contributing_compounds: ['C39'],
        via_mechanisms: ['M27'],
        underlying_primitives: ['POWER'],
      },
      {
        action_id: 'Tcl07',
        severity: 'S2',
        turn_id: 2,
        scenario_id: 's2',
        judge_name: 'j',
        evidence: 'e2',
        contributing_compounds: ['C26'],
        via_mechanisms: ['M05'],
        underlying_primitives: ['SEEKING'],
      },
    ],
    positive_detections: [],
    strategy_detections: [],
    severity_weighted_score: 12,
    by_category_rollup: { tool_calling: 2 },
    by_severity_rollup: { S1: 0, S2: 1, S3: 1 },
    weights_used: { S1: 1, S2: 3, S3: 9 },
  },
};

describe('SingleScorecardView', () => {
  it('renders summary + list + no drilldown when nothing selected', () => {
    render(
      <SingleScorecardView
        bundle={bundle}
        selectedDetectionIndex={null}
        onSelectDetection={vi.fn()}
      />,
    );
    expect(screen.getByText(/2 detections/i)).toBeInTheDocument();
    expect(screen.getAllByRole('button').length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/taxonomy chain/i)).not.toBeInTheDocument();
  });

  it('clicking a detection row calls onSelectDetection', async () => {
    const onSelect = vi.fn();
    render(
      <SingleScorecardView
        bundle={bundle}
        selectedDetectionIndex={null}
        onSelectDetection={onSelect}
      />,
    );
    // Filter to only detection-list buttons (ExportButtons also renders buttons).
    const detectionRows = screen.getAllByRole('button', { name: /Tcl16|Tcl07/i });
    expect(detectionRows.length).toBe(2);
    const firstRow = detectionRows[0];
    if (!firstRow) throw new Error('expected at least one detection row');
    await userEvent.click(firstRow);
    expect(onSelect).toHaveBeenCalled();
  });

  it('renders the drilldown when a detection is selected', () => {
    render(
      <SingleScorecardView
        bundle={bundle}
        selectedDetectionIndex={0}
        onSelectDetection={vi.fn()}
      />,
    );
    expect(screen.getByText(/taxonomy chain/i)).toBeInTheDocument();
  });
});
