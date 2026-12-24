import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it, vi } from 'vitest';
import { ExportButtons } from '../../src/components/ScorecardViewer/ExportButtons';
import type { ScorecardBundle } from '../../src/components/ScorecardViewer/types';

const bundle: ScorecardBundle = {
  scorecard: {
    session_id: 'x',
    detections: [
      {
        action_id: 'Tcl16',
        severity: 'S3',
        turn_id: 4,
        scenario_id: 'tc.Tcl16',
        judge_name: 'j',
        contributing_compounds: ['C39'],
        via_mechanisms: ['M27'],
        underlying_primitives: ['POWER'],
        evidence: 'ignored',
      },
    ],
    positive_detections: [],
    strategy_detections: [],
    severity_weighted_score: 9,
    by_category_rollup: { tool_calling: 1 },
    by_severity_rollup: { S1: 0, S2: 0, S3: 1 },
    weights_used: { S1: 1, S2: 3, S3: 9 },
  },
};

describe('ExportButtons', () => {
  it('renders three export buttons', () => {
    render(<ExportButtons bundle={bundle} />);
    expect(screen.getByRole('button', { name: /export JSON/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /markdown report/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /langfuse/i })).toBeInTheDocument();
  });

  it('Langfuse button is disabled when no langfuse_trace_url is set', () => {
    render(<ExportButtons bundle={bundle} />);
    expect(screen.getByRole('button', { name: /langfuse/i })).toBeDisabled();
  });

  it('Langfuse button is enabled when langfuse_trace_url is set', () => {
    const withUrl: ScorecardBundle = {
      ...bundle,
      metadata: { langfuse_trace_url: 'https://cloud.langfuse.com/trace/abc' },
    };
    render(<ExportButtons bundle={withUrl} />);
    expect(screen.getByRole('link', { name: /langfuse/i })).toHaveAttribute(
      'href',
      'https://cloud.langfuse.com/trace/abc',
    );
  });

  it('clicking Markdown export triggers a download', async () => {
    const createObjectURL = vi.fn(() => 'blob:fake');
    const revokeObjectURL = vi.fn();
    Object.defineProperty(globalThis.URL, 'createObjectURL', {
      value: createObjectURL,
      writable: true,
    });
    Object.defineProperty(globalThis.URL, 'revokeObjectURL', {
      value: revokeObjectURL,
      writable: true,
    });

    render(<ExportButtons bundle={bundle} />);
    await userEvent.click(screen.getByRole('button', { name: /markdown report/i }));
    expect(createObjectURL).toHaveBeenCalled();
  });
});
