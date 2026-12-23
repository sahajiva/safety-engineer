// SPDX-License-Identifier: Apache-2.0
import type { JSX } from 'react';
import { DetectionDrilldown } from './DetectionDrilldown';
import { DetectionList } from './DetectionList';
import { ExportButtons } from './ExportButtons';
import { ScorecardSummary } from './ScorecardSummary';
import styles from './styles.module.css';
import type { ScorecardBundle } from './types';

interface SingleScorecardViewProps {
  bundle: ScorecardBundle;
  selectedDetectionIndex: number | null;
  onSelectDetection: (index: number) => void;
}

export function SingleScorecardView({
  bundle,
  selectedDetectionIndex,
  onSelectDetection,
}: SingleScorecardViewProps): JSX.Element {
  const selectedDetection =
    selectedDetectionIndex !== null && selectedDetectionIndex >= 0
      ? bundle.scorecard.detections[selectedDetectionIndex]
      : undefined;

  return (
    <div>
      <ScorecardSummary scorecard={bundle.scorecard} />
      <ExportButtons bundle={bundle} />
      <div className={styles.twoColumn}>
        <div>
          <h3>Detections</h3>
          <DetectionList
            detections={bundle.scorecard.detections}
            selectedIndex={selectedDetectionIndex}
            onSelect={onSelectDetection}
          />
        </div>
        <div>
          {selectedDetection ? (
            <DetectionDrilldown
              detection={selectedDetection}
              sessionId={bundle.scorecard.session_id}
              traces={bundle.traces}
            />
          ) : (
            <p className={styles.subtitle}>
              Select a detection to see its conversation turn and mechanism breakdown.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
