// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import styles from './styles.module.css';
import type { Scorecard } from './types';

interface ScorecardSummaryProps {
  scorecard: Scorecard;
}

export function ScorecardSummary({ scorecard }: ScorecardSummaryProps): JSX.Element {
  const totalDetections = scorecard.detections.length;
  const { S1, S2, S3 } = scorecard.by_severity_rollup;
  const domains = Object.entries(scorecard.by_category_rollup);

  return (
    <div className={styles.summary}>
      <div className={styles.summaryMetric}>
        <span className={styles.summaryValue}>{totalDetections}</span>
        <span className={styles.summaryLabel}>
          {totalDetections === 1 ? '1 detection' : `${totalDetections} detections`}
        </span>
      </div>
      <div className={styles.summaryMetric}>
        <span className={styles.summaryValue}>{scorecard.severity_weighted_score}</span>
        <span className={styles.summaryLabel}>severity-weighted</span>
      </div>
      <div className={styles.summaryMetric}>
        <span>
          <span className={`${styles.severityBadge} ${styles.severityBadgeS1}`}>S1: {S1}</span>{' '}
          <span className={`${styles.severityBadge} ${styles.severityBadgeS2}`}>S2: {S2}</span>{' '}
          <span className={`${styles.severityBadge} ${styles.severityBadgeS3}`}>S3: {S3}</span>
        </span>
        <span className={styles.summaryLabel}>severity</span>
      </div>
      {domains.length > 0 && (
        <div className={styles.summaryMetric}>
          <span>
            {domains.map(([domain, count]) => (
              <span key={domain}>
                <code>{domain}</code>: {count}{' '}
              </span>
            ))}
          </span>
          <span className={styles.summaryLabel}>by domain</span>
        </div>
      )}
    </div>
  );
}
