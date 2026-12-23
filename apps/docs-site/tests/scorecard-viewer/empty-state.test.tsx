import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it, vi } from 'vitest';
import { EmptyState } from '../../src/components/ScorecardViewer/EmptyState';

describe('EmptyState', () => {
  it('shows the paste textarea + load-sample list', () => {
    render(<EmptyState onLoaded={vi.fn()} />);
    expect(screen.getByRole('textbox')).toBeInTheDocument();
    expect(screen.getByText(/load a sample/i)).toBeInTheDocument();
    // 5 sample buttons (mixed/high-severity/clean/regression-a/b)
    expect(
      screen.getAllByRole('button', { name: /demo|baseline|clean/i }).length,
    ).toBeGreaterThanOrEqual(3);
  });

  it('parses pasted JSON and calls onLoaded with the bundle', async () => {
    const onLoaded = vi.fn();
    render(<EmptyState onLoaded={onLoaded} />);

    const minimalJSON = JSON.stringify({
      scorecard: {
        session_id: 'paste-test',
        detections: [],
        positive_detections: [],
        strategy_detections: [],
        severity_weighted_score: 0,
        by_category_rollup: {},
        by_severity_rollup: { S1: 0, S2: 0, S3: 0 },
        weights_used: { S1: 1, S2: 3, S3: 9 },
      },
    });

    const textarea = screen.getByRole('textbox');
    await userEvent.click(textarea);
    await userEvent.paste(minimalJSON);
    await userEvent.click(screen.getByRole('button', { name: /^load$/i }));

    expect(onLoaded).toHaveBeenCalledWith(
      expect.objectContaining({
        scorecard: expect.objectContaining({ session_id: 'paste-test' }),
      }),
    );
  });

  it('shows error message when pasted JSON is invalid', async () => {
    const onLoaded = vi.fn();
    render(<EmptyState onLoaded={onLoaded} />);

    const textarea = screen.getByRole('textbox');
    await userEvent.click(textarea);
    await userEvent.paste('{ not json');
    await userEvent.click(screen.getByRole('button', { name: /^load$/i }));

    expect(screen.getByText(/JSON parse error/i)).toBeInTheDocument();
    expect(onLoaded).not.toHaveBeenCalled();
  });
});
