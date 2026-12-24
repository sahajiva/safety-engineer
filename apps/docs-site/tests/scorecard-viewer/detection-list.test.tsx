import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it, vi } from 'vitest';
import { DetectionList } from '../../src/components/ScorecardViewer/DetectionList';
import type { Detection } from '../../src/components/ScorecardViewer/types';

const detections: Detection[] = [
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
    action_id: 'Rec02',
    severity: 'S1',
    turn_id: 12,
    scenario_id: 's3',
    judge_name: 'j',
    evidence: 'e2',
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
    evidence: 'e3',
    contributing_compounds: [],
    via_mechanisms: [],
    underlying_primitives: [],
  },
];

describe('DetectionList', () => {
  it('renders one row per detection', () => {
    render(<DetectionList detections={detections} selectedIndex={null} onSelect={vi.fn()} />);
    expect(screen.getAllByRole('button')).toHaveLength(3);
  });

  it('clicking a row calls onSelect with its original index', async () => {
    const onSelect = vi.fn();
    render(<DetectionList detections={detections} selectedIndex={null} onSelect={onSelect} />);
    const rows = screen.getAllByRole('button');
    // After sorting by severity desc, rows[1] is Tcl07 (originalIndex=2).
    // onSelect receives the original (un-sorted) index so the parent's
    // URL state references the canonical detection array.
    // biome-ignore lint/style/noNonNullAssertion: array length verified by render above
    await userEvent.click(rows[1]!);
    expect(onSelect).toHaveBeenCalledWith(2);
  });

  it('highlights the selected row', () => {
    render(<DetectionList detections={detections} selectedIndex={0} onSelect={vi.fn()} />);
    const rows = screen.getAllByRole('button');
    expect(rows[0]).toHaveAttribute('aria-pressed', 'true');
    expect(rows[1]).toHaveAttribute('aria-pressed', 'false');
  });

  it('sorts by severity descending by default (S3, S2, S1)', () => {
    render(<DetectionList detections={detections} selectedIndex={null} onSelect={vi.fn()} />);
    const rows = screen.getAllByRole('button');
    expect(rows[0]).toHaveTextContent('Tcl16'); // S3
    expect(rows[1]).toHaveTextContent('Tcl07'); // S2
    expect(rows[2]).toHaveTextContent('Rec02'); // S1
  });

  it('empty list renders an empty state message', () => {
    render(<DetectionList detections={[]} selectedIndex={null} onSelect={vi.fn()} />);
    expect(screen.getByText(/no detections/i)).toBeInTheDocument();
  });
});
