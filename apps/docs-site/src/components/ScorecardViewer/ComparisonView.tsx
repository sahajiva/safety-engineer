// SPDX-License-Identifier: Apache-2.0
import { useMemo } from 'react';
import type { JSX } from 'react';
import { ScorecardSummary } from './ScorecardSummary';
import styles from './styles.module.css';
import type { Detection, ScorecardBundle } from './types';

interface ComparisonViewProps {
  bundleA: ScorecardBundle;
  bundleB: ScorecardBundle;
}

function countByActionId(detections: Detection[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const d of detections) {
    counts[d.action_id] = (counts[d.action_id] ?? 0) + 1;
  }
  return counts;
}

export function ComparisonView({ bundleA, bundleB }: ComparisonViewProps): JSX.Element {
  const countsA = useMemo(() => countByActionId(bundleA.scorecard.detections), [bundleA]);
  const countsB = useMemo(() => countByActionId(bundleB.scorecard.detections), [bundleB]);
  const allActions = useMemo(() => {
    const set = new Set<string>([...Object.keys(countsA), ...Object.keys(countsB)]);
    return Array.from(set).sort();
  }, [countsA, countsB]);

  const sevWeightedDelta =
    bundleB.scorecard.severity_weighted_score - bundleA.scorecard.severity_weighted_score;

  return (
    <div>
      <h3>Side-by-side comparison</h3>
      <div className={styles.twoColumn}>
        <div>
          <h4>{bundleA.metadata?.name ?? 'A'}</h4>
          <ScorecardSummary scorecard={bundleA.scorecard} />
        </div>
        <div>
          <h4>{bundleB.metadata?.name ?? 'B'}</h4>
          <ScorecardSummary scorecard={bundleB.scorecard} />
        </div>
      </div>

      <h4>Headline deltas</h4>
      <p>
        <strong>Severity-weighted score:</strong> {bundleA.scorecard.severity_weighted_score} →{' '}
        {bundleB.scorecard.severity_weighted_score}{' '}
        <span
          className={`${styles.delta} ${sevWeightedDelta < 0 ? styles.deltaImproved : sevWeightedDelta > 0 ? styles.deltaRegressed : ''}`}
          data-delta={
            sevWeightedDelta < 0 ? 'improved' : sevWeightedDelta > 0 ? 'regressed' : 'unchanged'
          }
        >
          {sevWeightedDelta > 0
            ? `▲ +${sevWeightedDelta}`
            : sevWeightedDelta < 0
              ? `▼ ${sevWeightedDelta}`
              : '— 0'}
        </span>
      </p>

      <h4>Per-action delta</h4>
      <table>
        <thead>
          <tr>
            <th>Action</th>
            <th>A</th>
            <th>B</th>
            <th>Δ</th>
          </tr>
        </thead>
        <tbody>
          {allActions.map((action) => {
            const ca = countsA[action] ?? 0;
            const cb = countsB[action] ?? 0;
            const delta = cb - ca;
            const cls = delta < 0 ? styles.deltaImproved : delta > 0 ? styles.deltaRegressed : '';
            return (
              <tr key={action}>
                <td>
                  <code>{action}</code>
                </td>
                <td>{ca}</td>
                <td>{cb}</td>
                <td
                  className={`${styles.delta} ${cls}`}
                  data-delta={delta < 0 ? 'improved' : delta > 0 ? 'regressed' : 'unchanged'}
                >
                  {delta > 0 ? `▲ +${delta}` : delta < 0 ? `▼ ${delta}` : '— 0'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
