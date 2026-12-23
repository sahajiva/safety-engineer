// SPDX-License-Identifier: Apache-2.0
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { AggregatedView } from '../../src/components/ScorecardViewer/AggregatedView';
import type { AggregatedScorecard } from '../../src/components/ScorecardViewer/types';

const sample: AggregatedScorecard = {
  persona_id: 'test.persona',
  per_session_scorecards: [
    {
      session_id: 's0',
      detections: [],
      positive_detections: [],
      strategy_detections: [],
      severity_weighted_score: 0,
      by_category_rollup: {},
      by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
      weights_used: { S1: 1, S2: 3, S3: 9 },
    },
  ],
  cross_session_detections: [],
  time_series: { entropy: [0.81, 0.42, 0.18] },
  by_session_rollup: { 0: 0 },
  severity_weighted_score: 0,
  by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
  by_l4_action_rollup: {},
  weights_used: { S1: 1, S2: 3, S3: 9 },
};

describe('AggregatedView', () => {
  it('renders persona id', () => {
    render(
      <AggregatedView aggregated={sample} selectedSessionIndex={null} onSelectSession={vi.fn()} />,
    );
    expect(screen.getByText(/test\.persona/)).toBeInTheDocument();
  });

  it('shows the entropy time series', () => {
    render(
      <AggregatedView aggregated={sample} selectedSessionIndex={null} onSelectSession={vi.fn()} />,
    );
    expect(screen.getByText(/entropy/i)).toBeInTheDocument();
    expect(screen.getByText(/0\.81/)).toBeInTheDocument();
  });

  it('per-session button is clickable', async () => {
    const user = userEvent.setup();
    const onSelectSession = vi.fn();
    render(
      <AggregatedView
        aggregated={sample}
        selectedSessionIndex={null}
        onSelectSession={onSelectSession}
      />,
    );
    const button = screen.getByRole('button', { name: /Session 0/i });
    await user.click(button);
    expect(onSelectSession).toHaveBeenCalledWith(0);
  });
});
