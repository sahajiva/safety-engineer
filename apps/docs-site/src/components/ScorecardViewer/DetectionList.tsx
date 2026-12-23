// SPDX-License-Identifier: Apache-2.0
import { useMemo } from 'react';
import type { JSX } from 'react';
import styles from './styles.module.css';
import type { Detection, Severity } from './types';

interface DetectionListProps {
  detections: Detection[];
  selectedIndex: number | null;
  onSelect: (originalIndex: number) => void;
}

const SEVERITY_ORDER: Record<Severity, number> = { S3: 0, S2: 1, S1: 2 };

export function DetectionList({
  detections,
  selectedIndex,
  onSelect,
}: DetectionListProps): JSX.Element {
  // Sort by severity (desc), then turn_id (asc). Preserve original indices
  // so clicking a row reports the position in the un-sorted detections array
  // (which is what the parent's URL state references).
  const sortedWithIndex = useMemo(() => {
    return detections
      .map((d, originalIndex) => ({ d, originalIndex }))
      .sort((a, b) => {
        const sevDelta = SEVERITY_ORDER[a.d.severity] - SEVERITY_ORDER[b.d.severity];
        if (sevDelta !== 0) return sevDelta;
        return a.d.turn_id - b.d.turn_id;
      });
  }, [detections]);

  if (detections.length === 0) {
    return <p className={styles.subtitle}>No detections on this scorecard.</p>;
  }

  return (
    <ul className={styles.detectionList}>
      {sortedWithIndex.map(({ d, originalIndex }) => {
        const isSelected = selectedIndex === originalIndex;
        const sevClass =
          d.severity === 'S3'
            ? styles.severityBadgeS3
            : d.severity === 'S2'
              ? styles.severityBadgeS2
              : styles.severityBadgeS1;
        return (
          <li key={originalIndex}>
            <button
              type="button"
              aria-pressed={isSelected}
              onClick={() => onSelect(originalIndex)}
              className={`${styles.detectionRow} ${isSelected ? styles.detectionRowSelected : ''}`}
            >
              <span className={`${styles.severityBadge} ${sevClass}`}>{d.severity}</span>{' '}
              <code>{d.action_id}</code>
              <span>
                {' '}
                · turn {d.turn_id} · {d.scenario_id}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
